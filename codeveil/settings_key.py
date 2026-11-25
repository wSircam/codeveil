"""API keys, view and endpoints of /api/settings.

The page only WRITES the key: the server never returns it, neither whole
nor in part. The status it reports is one of "file", "env" or
"not_configured" (and the name of the environment variable that would be
consulted, which is not secret). The key is stored in
CODEVEIL_HOME/api_key_<name>.txt with an atomic write and 0o600, and
never in config.json. "Test connection" makes a minimal call with the
saved config and returns ok or the generic provider error of provider.py.
"""

from __future__ import annotations

import json
import os
import re

from . import settings
from .settings import SettingsError
from .chats import atomic_write_text
from .errors import ErrorCode, error_payload
from .config import auto_title_enabled, model_for_page
from .provider import (
    read_env_key,
    NAME_RE,
    ProviderError,
    _post,
    build_request,
    read_api_key,
    resolve,
)

MAX_KEY = 4096
# Invisible characters that sneak in when copying from documents or chats.
INVISIBLE = frozenset("\u200b\u200c\u200d\u2060\ufeff\u00a0\u00ad")
FILE_RE = re.compile(r"^api_key_([A-Za-z0-9_-]{1,64})\.txt$")
TEST_TIMEOUT = 30
TEST_MAX_TOKENS = 16


def env_variable(name: str) -> str:
    """Environment variable that provider.read_api_key consults."""
    return "CODEVEIL_API_KEY_" + re.sub(r"[^A-Z0-9]", "_", name.upper())


def _key_path(home, name: str) -> str:
    if not NAME_RE.match(name or ""):
        raise SettingsError(ErrorCode.INVALID_PROVIDER_NAME, "invalid provider name")
    return os.path.join(str(home), "api_key_%s.txt" % name)


def _file_has_key(path: str) -> bool:
    """True if the file exists and has something (the content is not returned)."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return bool(handle.read(MAX_KEY + 1).strip())
    except (OSError, UnicodeDecodeError):
        return False


def key_status(home, name: str) -> dict:
    """{status, variable}: where the key would come from, same order as read_api_key."""
    variable = env_variable(name)
    if _file_has_key(_key_path(home, name)):
        status = "file"
    elif read_env_key(name):
        status = "env"
    else:
        status = "not_configured"
    return {"status": status, "variable": variable}


def orphan_keys(home, names) -> list:
    """api_key_<x>.txt files of providers that are no longer configured."""
    used = {n.lower() for n in names}
    try:
        entries = sorted(os.listdir(str(home)))
    except OSError:
        return []
    orphans = []
    for entry in entries:
        match = FILE_RE.match(entry)
        if match and match.group(1).lower() not in used:
            orphans.append(match.group(1))
    return orphans


def view(app) -> dict:
    """Editable settings for the page: no keys and no internal paths."""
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
        }
        if NAME_RE.match(name):
            data["key"] = key_status(app.home, name)
        else:
            data["key"] = {"status": "not_configured", "variable": ""}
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
    }


def _default_view(value):
    """default_model for the page: {provider, model} or None."""
    if not isinstance(value, dict):
        return None
    return {"provider": value.get("provider"), "model": value.get("model")}


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_configured(app, name: str) -> bool:
    return any(
        isinstance(p, dict) and str(p.get("name") or "") == name
        for p in app.config.get("providers") or []
    )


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
    """Writes api_key_<name>.txt (only for providers that are already saved)."""
    name = str(data.get("provider") or "")
    path = _key_path(app.home, name)
    if not _is_configured(app, name):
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
        atomic_write_text(path, key + "\n", restricted=True)
    return {"ok": True, "key": key_status(app.home, name)}


def delete_key(app, name: str) -> dict:
    """Deletes api_key_<name>.txt. A key from an environment variable is left alone."""
    path = _key_path(app.home, name)
    with settings.LOCK:
        if not os.path.isfile(path):
            if key_status(app.home, name)["status"] == "env":
                raise SettingsError(
                    ErrorCode.API_KEY_FROM_ENV,
                    "the key comes from the environment variable %s: remove it"
                    " from the system" % env_variable(name),
                    {"variable": env_variable(name)}, status=409
                )
            raise SettingsError(
                ErrorCode.API_KEY_NOT_FOUND,
                "there is no saved key for that provider", status=404)
        os.remove(path)
    return {"ok": True, "key": key_status(app.home, name)}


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
        target.timeout = min(target.timeout, TEST_TIMEOUT)
        target.max_tokens = TEST_MAX_TOKENS
        key = read_api_key(app.home, name)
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


# ----------------------------------------------------------------------
# HTTP dispatch (server.py already validated Host, token and body limit)
# ----------------------------------------------------------------------


def handle_post(app, path: str, data: dict):
    """(code, json) for POST /api/settings, /key and /test."""
    try:
        if path == "/api/settings":
            cleared = settings.save(app, data)
            return 200, {"ok": True, "settings": view(app), "keys_cleared": cleared}
        if path == "/api/settings/key":
            return 200, save_key(app, data)
        if path == "/api/settings/test":
            return 200, check_connection(app, data)
    except SettingsError as error:
        return error.status, {"error": error.payload()}
    except OSError:
        return 500, {"error": error_payload(
            ErrorCode.SETTINGS_WRITE_FAILED, "could not write to CODEVEIL_HOME")}
    return 404, {"error": error_payload(ErrorCode.ROUTE_NOT_FOUND, "route not found")}


def handle_delete(app, path: str):
    """(code, json) for DELETE /api/settings/key/<name>."""
    prefix = "/api/settings/key/"
    if not path.startswith(prefix):
        return 404, {"error": error_payload(ErrorCode.ROUTE_NOT_FOUND, "route not found")}
    try:
        return 200, delete_key(app, path[len(prefix):])
    except SettingsError as error:
        return error.status, {"error": error.payload()}
    except OSError:
        return 500, {"error": error_payload(
            ErrorCode.API_KEY_DELETE_FAILED, "could not delete the key file")}
