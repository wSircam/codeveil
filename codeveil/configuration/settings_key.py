"""API keys, the settings view and the settings operations of the service.

The UI only WRITES the key: the service never returns it, neither whole
nor in part. It reports {status, storage}: status "saved",
"not_configured", "unreadable" or "target_changed", storage "keyring",
"file" or "". The key is stored through providers/keystore.py (system
keychain, or CODEVEIL_HOME/keys/ when no keychain is usable) and never in
config.json; the status comes from the keys.json index only. "Test connection" makes a minimal call with the
saved config and returns ok or the generic provider error of provider.py.
"""

from __future__ import annotations

import json

from . import settings
from .settings import SettingsError, _provider_target
from ..errors import ErrorCode, error_payload
from .config import auto_title_enabled, model_for_page
from ..providers import keystore
from ..providers.client import (
    NAME_RE,
    ProviderError,
    _post,
    build_request,
    read_api_key,
    resolve,
)

# Windows Credential Manager holds at most 2560 bytes (1280 UTF-16 chars):
# the same cap on every OS and backend, with margin.
MAX_KEY = 1024
# Invisible characters that sneak in when copying from documents or chats.
INVISIBLE = frozenset("\u200b\u200c\u200d\u2060\ufeff\u00a0\u00ad")
TEST_MAX_TOKENS = 16


def _check_name(name: str) -> str:
    if not NAME_RE.match(name or ""):
        raise SettingsError(ErrorCode.INVALID_PROVIDER_NAME, "invalid provider name")
    return name


def _provider(config, name: str):
    """The provider entry of config.json with that name, or None."""
    for item in (config or {}).get("providers") or []:
        if isinstance(item, dict) and str(item.get("name") or "") == name:
            return item
    return None


def key_status(home, name: str, provider=None) -> dict:
    """{status, storage} of a provider's key, from the index only.

    With the provider's config entry, a key saved for another type or
    baseURL reports "target_changed".
    """
    _check_name(name)
    target = _provider_target(provider) if isinstance(provider, dict) else None
    return keystore.status(home, name, target)


def orphan_keys(home, names) -> list:
    """Index names of saved keys whose provider is no longer configured."""
    used = {n.lower() for n in names}
    return [name for name in keystore.saved_names(home) if name not in used]


def view(app) -> dict:
    """Editable settings for the UI: no keys and no internal paths."""
    config = app.config
    providers = []
    for item in config.get("providers") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")
        models = []
        for model in item.get("models") or []:
            if model:
                models.append(model_for_page(model))
        data = {
            "name": name,
            "type": str(item.get("type") or "openai"),
            "baseURL": str(item.get("baseURL") or ""),
            "models": models,
            "max_tokens": item.get("max_tokens") if _is_number(item.get("max_tokens")) else None,
            "timeout": item.get("timeout") if _is_number(item.get("timeout")) else None,
            "stream": item.get("stream") is not False,
        }
        if NAME_RE.match(name):
            data["key"] = key_status(app.home, name, item)
        else:
            data["key"] = {"status": "not_configured", "storage": ""}
        providers.append(data)
    return {
        "providers": providers,
        "default_model": _default_view(config.get("default_model")),
        "timeout": config.get("timeout"),
        "chat_archive_after_days": config.get("chat_archive_after_days"),
        "chat_delete_after_archived_days": config.get("chat_delete_after_archived_days"),
        "auto_title": auto_title_enabled(config),
        "terms": app.preloaded_terms(),
        "user": app.user_names(),
        "orphan_keys": orphan_keys(app.home, [p["name"] for p in providers]),
        "key_storage": keystore.storage_kind(app.home, config),
    }


def _default_view(value):
    """default_model for the UI: {provider, model} or None."""
    if not isinstance(value, dict):
        return None
    return {"provider": value.get("provider"), "model": value.get("model")}


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_configured(app, name: str) -> bool:
    return _provider(app.config, name) is not None


def clean_key(key: str) -> str:
    """Removes what sneaks in when copying a key: spaces at the ends,
    line breaks and tabs (also inner ones, from a key split over several
    lines), invisible characters (zero-width space, BOM, non-breaking
    space) and a "Bearer " prefix pasted by mistake. A normal space in the
    middle is NOT removed (it usually means something extra was pasted):
    save_key rejects it with its position.
    """
    key = "".join(ch for ch in key if ch not in INVISIBLE).strip()
    parts = key.split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        key = parts[1]
    return "".join(ch for ch in key if ch not in "\r\n\t\v\f")


def save_key(app, data: dict) -> dict:
    """Saves the key in the key store (only for providers that are already
    saved) and records the provider's current type and baseURL with it."""
    name = _check_name(str(data.get("provider") or ""))
    provider = _provider(app.config, name)
    if provider is None:
        raise SettingsError(
            ErrorCode.PROVIDER_NOT_SAVED, "save the provider before configuring its key")
    key = data.get("key")
    if not isinstance(key, str):
        raise SettingsError(ErrorCode.API_KEY_INVALID, "invalid API key")
    key = clean_key(key)
    # Messages never quote the received key or parts of it.
    if not key:
        raise SettingsError(ErrorCode.API_KEY_EMPTY, "empty API key")
    if len(key) > MAX_KEY:
        raise SettingsError(
            ErrorCode.API_KEY_TOO_LONG,
            "API key too long (maximum %d characters)" % MAX_KEY, {"max": MAX_KEY})
    for position, ch in enumerate(key, start=1):
        if ch == " ":
            raise SettingsError(
                ErrorCode.API_KEY_HAS_SPACE,
                "API key with a space at position %d of %d: it looks like "
                "something extra was pasted" % (position, len(key)),
                {"position": position, "length": len(key)},
            )
        if ord(ch) < 33 or ord(ch) > 126:
            raise SettingsError(
                ErrorCode.API_KEY_BAD_CHARACTER,
                "API key with an invalid character at position %d of %d "
                "(only visible ASCII characters are accepted; check that no "
                "special character was copied)" % (position, len(key)),
                {"position": position, "length": len(key)},
            )
    with settings.LOCK:
        try:
            status = keystore.write(
                app.home, app.config, name, key, _provider_target(provider))
        except keystore.KeyStoreError:
            raise SettingsError(
                ErrorCode.API_KEY_STORE_FAILED, "could not store the API key",
                status=500) from None
    return {"ok": True, "key": status}


def delete_key(app, name: str) -> dict:
    """Deletes the saved key of a provider (configured or orphan) and its
    index entry."""
    _check_name(name)
    with settings.LOCK:
        try:
            found = keystore.delete(app.home, name)
        except keystore.KeyStoreError:
            raise SettingsError(
                ErrorCode.API_KEY_DELETE_FAILED, "could not delete the saved key",
                status=500) from None
        if not found:
            raise SettingsError(
                ErrorCode.API_KEY_NOT_FOUND,
                "there is no saved key for that provider", status=404)
    return {"ok": True, "key": key_status(app.home, name, _provider(app.config, name))}


KEY_TARGET_CHOICES = ("keep", "clear")


def confirm_key_target(app, name: str, choice: str) -> dict:
    """Answers a key whose recorded target differs from the provider's
    current type and baseURL (status target_changed, e.g. config.json was
    edited by hand): "keep" records the current target (the key will be
    sent there), "clear" deletes the saved key and its index entry."""
    _check_name(name)
    if choice not in KEY_TARGET_CHOICES:
        raise SettingsError(ErrorCode.INVALID_SETTINGS, "invalid choice (keep or clear)")
    provider = _provider(app.config, name)
    with settings.LOCK:
        if keystore.entry(app.home, name) is None:
            raise SettingsError(
                ErrorCode.API_KEY_NOT_FOUND,
                "there is no saved key for that provider", status=404)
        if choice == "clear" or provider is None:
            try:
                keystore.delete(app.home, name)
            except keystore.KeyStoreError:
                raise SettingsError(
                    ErrorCode.API_KEY_DELETE_FAILED, "could not delete the saved key",
                    status=500) from None
        else:
            keystore.set_target(app.home, name, _provider_target(provider))
    return {"ok": True, "key": key_status(app.home, name, provider)}


def check_connection(app, data: dict) -> dict:
    """Minimal call ("ping") to the saved provider and model.

    Returns {ok: true, message} or {ok: false, error} with the
    error object of provider.py (a provider HTTP error is passed through
    unmodified; never the key).
    """
    name = str(data.get("provider") or "")
    model = str(data.get("model") or "") or None
    if not _is_configured(app, name):
        return {"ok": False, "error": error_payload(
            ErrorCode.PROVIDER_NOT_SAVED, "save the provider before testing it")}
    try:
        target = resolve(app.config, name, model)
        target.max_tokens = TEST_MAX_TOKENS
        key = read_api_key(app.home, name, target.key_target)
        url, headers, body = build_request(
            target, key, "Reply only: ok", [{"role": "user", "content": "ping"}]
        )
        if target.type == "openai" and target.reasoning_effort == "default":
            # OpenAI reasoning models reject max_tokens: with "Reasoning:
            # effort" other than default it is not sent (and the ping sends
            # reasoning_effort, which tests that the model accepts it).
            body_data = json.loads(body.decode("utf-8"))
            body_data["max_tokens"] = TEST_MAX_TOKENS
            body = json.dumps(body_data).encode("utf-8")
        _post(target, url, headers, body)
    except ProviderError as error:
        return {"ok": False, "error": error.payload()}
    return {"ok": True, "message": "connection OK with %s / %s" % (name, target.model)}
