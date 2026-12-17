"""Settings editable from the UI.

Validates and saves in CODEVEIL_HOME/config.json ONLY the keys the UI
can change (providers, default_model, timeout, chat_archive_after_days,
chat_delete_after_archived_days, auto_title) and the personal lists terms.txt and
user.txt. Everything else in config.json (ai_root, view_access,
unknown keys) is kept as is: the UI cannot move folders. The UI uses
the same key names as config.json.
Writes are atomic, with 0o600 permissions when the system allows it.

The API key NEVER goes through here: it lives in the key store
(providers/keystore.py) and is handled by settings_key.py. No error message quotes received values.
"""

from __future__ import annotations

import json
import os
import threading

from ..chat.chats import atomic_write_text
from ..errors import AppError, ErrorCode
from .config import (
    DEFAULT_API_TIMEOUT,
    DEFAULT_ARCHIVE_DAYS,
    DEFAULT_DELETE_DAYS,
    DEFAULT_REASONING_DISPLAY,
    DEFAULT_REASONING_EFFORT,
    MAX_DAYS,
    REASONING_DISPLAY,
    REASONING_EFFORT,
)
from .. import migrations
from ..providers import keystore
from ..providers.client import NAME_RE, TYPES, ProviderError, _base_url, key_target

EDITABLE = (
    "providers",
    "default_model",
    "timeout",
    "chat_archive_after_days",
    "chat_delete_after_archived_days",
    "auto_title",
)
MAX_PROVIDERS = 20
MAX_MODELS = 50
MAX_TEXT = 200
MAX_LINES = 1000
MAX_URL = 500
LOCK = threading.Lock()


class SettingsError(AppError):
    """Invalid or unsavable setting: error code, message, params and status class."""


def _text(value, field: str, required: bool = True, max_length: int = MAX_TEXT) -> str:
    """Single-line text, without control characters and with a cap."""
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise SettingsError(
            ErrorCode.SETTING_NOT_TEXT, "%s: must be text" % field, {"field": field})
    value = value.strip()
    if required and not value:
        raise SettingsError(
            ErrorCode.SETTING_EMPTY, "%s: cannot be empty" % field, {"field": field})
    if len(value) > max_length or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise SettingsError(
            ErrorCode.SETTING_INVALID_TEXT, "%s: invalid or too long text" % field,
            {"field": field})
    return value


def _number(value, field: str, minimum: float, maximum: float, integer: bool):
    """Number in [minimum, maximum]; None if empty."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise SettingsError(
            ErrorCode.SETTING_NOT_NUMBER, "%s: must be a number" % field, {"field": field})
    try:
        number = int(value) if integer else float(value)
    except (TypeError, ValueError):
        raise SettingsError(
            ErrorCode.SETTING_NOT_NUMBER, "%s: must be a number" % field,
            {"field": field}) from None
    if integer and isinstance(value, float) and value != int(value):
        raise SettingsError(
            ErrorCode.SETTING_NOT_INTEGER, "%s: must be a whole number" % field,
            {"field": field})
    if not minimum <= number <= maximum:
        raise SettingsError(
            ErrorCode.SETTING_OUT_OF_RANGE,
            "%s: out of range (%g to %g)" % (field, minimum, maximum),
            {"field": field, "min": minimum, "max": maximum})
    if not integer and number == int(number):
        number = int(number)
    return number


def _boolean(value, field: str, default: bool) -> bool:
    """True or false; the default if absent. Anything else is rejected."""
    if value is None:
        return default
    if not isinstance(value, bool):
        raise SettingsError(
            ErrorCode.SETTING_NOT_BOOLEAN, "%s: must be true or false" % field,
            {"field": field})
    return value


def _models(value, label: str) -> list:
    if not isinstance(value, list) or not value:
        raise SettingsError(
            ErrorCode.MODELS_REQUIRED, "%s: add at least one model" % label,
            {"provider": label})
    if len(value) > MAX_MODELS:
        raise SettingsError(
            ErrorCode.TOO_MANY_MODELS, "%s: too many models" % label, {"provider": label})
    models, seen = [], set()
    for item in value:
        if not isinstance(item, dict):
            raise SettingsError(
                ErrorCode.INVALID_MODEL, "%s: invalid model" % label, {"provider": label})
        ident = _text(item.get("id"), label + ", model id")
        if ident in seen:
            raise SettingsError(
                ErrorCode.DUPLICATE_MODEL_ID, "%s: duplicate model id" % label,
                {"provider": label})
        seen.add(ident)
        name = _text(item.get("name"), label + ", display name", False)
        display = item.get("reasoning_display", DEFAULT_REASONING_DISPLAY)
        if display not in REASONING_DISPLAY:
            raise SettingsError(
                ErrorCode.INVALID_REASONING_DISPLAY,
                "%s: invalid reasoning display (hidden, final or live)" % label,
                {"provider": label})
        effort = item.get("reasoning_effort", DEFAULT_REASONING_EFFORT)
        if effort not in REASONING_EFFORT:
            raise SettingsError(
                ErrorCode.INVALID_REASONING_EFFORT,
                "%s: invalid reasoning effort (default, low, medium or high)"
                % label, {"provider": label})
        models.append({
            "id": ident,
            "name": name or ident,
            "reasoning_display": display,
            "reasoning_effort": effort,
        })
    return models


def _provider(item, index: int) -> dict:
    label = "provider %d" % (index + 1)
    if not isinstance(item, dict):
        raise SettingsError(
            ErrorCode.INVALID_PROVIDER_FORMAT, "%s: invalid format" % label,
            {"provider": label})
    name = item.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name.strip()):
        raise SettingsError(
            ErrorCode.INVALID_PROVIDER_NAME,
            "%s: invalid name (letters, digits, - or _)" % label, {"provider": label})
    name = name.strip()
    label = "provider " + name
    kind = str(item.get("type") or "").strip().lower()
    if kind not in TYPES:
        raise SettingsError(
            ErrorCode.INVALID_PROVIDER_TYPE,
            "%s: invalid type (openai or anthropic)" % label, {"provider": label})
    url = _text(item.get("baseURL"), label + ", baseURL", True, MAX_URL)
    try:
        url = _base_url(url)
    except ProviderError as error:
        raise SettingsError(
            error.code, "%s: %s" % (label, error), {"provider": label}) from None
    if kind == "anthropic" and url.lower().endswith("/v1"):
        raise SettingsError(
            ErrorCode.ANTHROPIC_BASE_URL_NO_V1,
            "%s: for anthropic the baseURL is only the host (no /v1)" % label,
            {"provider": label},
        )
    clean = {"name": name, "type": kind, "baseURL": url}
    clean["models"] = _models(item.get("models"), label)
    max_tokens = _number(item.get("max_tokens"), label + ", max_tokens", 1, 1000000, True)
    if max_tokens is not None:
        clean["max_tokens"] = max_tokens
    timeout = _number(item.get("timeout"), label + ", timeout", 1, 3600, False)
    if timeout is not None:
        clean["timeout"] = timeout
    # Streaming is on unless turned off: only false is written.
    if _boolean(item.get("stream"), label + ", streaming", True) is False:
        clean["stream"] = False
    return clean


def _providers(value) -> list:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_PROVIDERS:
        raise SettingsError(
            ErrorCode.INVALID_PROVIDERS_LIST, "providers: invalid list")
    result, seen = [], set()
    for index, item in enumerate(value):
        clean = _provider(item, index)
        # Case-insensitive: the key files would clash (Windows does not
        # distinguish file name case).
        key = clean["name"].lower()
        if key in seen:
            raise SettingsError(
                ErrorCode.DUPLICATE_PROVIDER_NAME, "providers: duplicate name")
        seen.add(key)
        result.append(clean)
    return result


def _default(value, providers: list):
    if not value or not providers:
        return None
    if not isinstance(value, dict):
        raise SettingsError(ErrorCode.INVALID_DEFAULT_MODEL, "invalid default model")
    name = str(value.get("provider") or "")
    model = str(value.get("model") or "")
    for item in providers:
        if item["name"] == name:
            if any(m["id"] == model for m in item["models"]):
                return {"provider": name, "model": model}
    raise SettingsError(
        ErrorCode.DEFAULT_MODEL_NOT_CONFIGURED,
        "the default model is not among the configured ones")


def _lines(value, field: str) -> list:
    """List of terms: a list of texts or a text with one term per line."""
    if value is None:
        return []
    if isinstance(value, str):
        value = value.split("\n")
    if not isinstance(value, list) or len(value) > MAX_LINES:
        raise SettingsError(
            ErrorCode.SETTING_INVALID_LIST, "%s: invalid list" % field, {"field": field})
    lines = []
    for item in value:
        text = _text(item, field, False)
        if text and not text.startswith("#") and text not in lines:
            lines.append(text)
    return lines


def validate(data: dict) -> dict:
    """Clean settings from the UI request; SettingsError if it is not valid."""
    if not isinstance(data, dict):
        raise SettingsError(ErrorCode.INVALID_SETTINGS, "invalid settings")
    providers = _providers(data.get("providers"))
    timeout = _number(data.get("timeout"), "global timeout", 1, 3600, False)
    archive = _number(
        data.get("chat_archive_after_days"), "days to archive", 1, MAX_DAYS, True
    )
    delete = _number(
        data.get("chat_delete_after_archived_days"),
        "days to delete archived chats", 1, MAX_DAYS, True,
    )
    return {
        "providers": providers,
        "default_model": _default(data.get("default_model"), providers),
        "timeout": timeout if timeout is not None else DEFAULT_API_TIMEOUT,
        "chat_archive_after_days": archive if archive is not None else DEFAULT_ARCHIVE_DAYS,
        "chat_delete_after_archived_days": delete if delete is not None else DEFAULT_DELETE_DAYS,
        "auto_title": _boolean(data.get("auto_title"), "automatic chat titles", True),
        "terms": _lines(data.get("terms"), "sensitive terms"),
        "user": _lines(data.get("user"), "personal names"),
    }


def read_raw_config(home) -> dict:
    """config.json exactly as it is on disk ({} if it does not exist).

    If it exists but is malformed, saving is rejected: overwriting it
    would lose what the human wrote by hand.
    """
    path = os.path.join(str(home), "config.json")
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict):
        raise SettingsError(
            ErrorCode.CONFIG_MALFORMED,
            "config.json is malformed: fix it by hand before saving", status=409
        )
    # A config.json of a newer codeveil is never rewritten in an older format.
    migrations.check_supported(migrations.CONFIG, data)
    return data


CONFIG_WARNING = (
    "Edit this file with care. Prefer the Settings screen in the app; manual"
    " changes can break the app or send your API key to a different host."
)


def write_config(home, raw: dict) -> None:
    """Writes config.json atomically with `_warning` as the first key and
    the current schema_version (migrations.CONFIG) as the second one.

    The warning is always restored to its canonical text (even if the user
    removed or edited it); every other key is kept as is, in order.
    """
    data = {"_warning": CONFIG_WARNING, migrations.CONFIG.key: migrations.CONFIG.current}
    for key, value in raw.items():
        if key not in data:
            data[key] = value
    text = json.dumps(data, ensure_ascii=True, indent=2) + "\n"
    atomic_write_text(os.path.join(str(home), "config.json"), text, restricted=True)


def _save_list(home, name: str, lines: list, current: list) -> None:
    """Rewrites terms.txt or user.txt only if the list changed (so the
    comments of a hand-edited file are kept)."""
    if lines == current:
        return
    text = "".join(line + "\n" for line in lines)
    atomic_write_text(os.path.join(str(home), name), text, restricted=True)


def _provider_target(item) -> tuple:
    """(type, normalized baseURL) a stored key would be sent to."""
    return key_target(item)


def _old_providers(raw_providers) -> dict:
    """Providers of config.json on disk by lowercase name."""
    old = {}
    for item in raw_providers if isinstance(raw_providers, list) else []:
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            old[item["name"].strip().lower()] = item
    return old


def _rename_of(data, old: dict, new_providers) -> tuple:
    """(old name, new name) of the provider renamed by this save, or None.

    The UI sends renamed: {"from", "to"}; it is only taken when "from" is a
    provider on disk that is no longer in the new list and "to" is in it.
    """
    renamed = data.get("renamed") if isinstance(data, dict) else None
    if not isinstance(renamed, dict):
        return None
    source = renamed.get("from")
    dest = renamed.get("to")
    if not isinstance(source, str) or not isinstance(dest, str):
        return None
    source, dest = source.strip(), dest.strip()
    new_names = {item["name"].lower(): item["name"] for item in new_providers}
    if (source.lower() not in old or source.lower() in new_names
            or dest.lower() not in new_names or not NAME_RE.match(source)):
        return None
    return (str(old[source.lower()].get("name") or source).strip(), new_names[dest.lower()])


def _retarget_keys(home, config, old_providers, new_providers, choices, rename=None) -> list:
    """Applies the key side of a settings save. Must be called with LOCK held,
    before config.json is written.

    A provider whose type or baseURL changed and that has a saved key (an
    index entry: saved, unreadable or target_changed) needs a choice in
    `choices` ({new name: "keep" | "clear"}); if any is missing, raises
    api_key_retarget_confirm (409) before anything is changed. "keep"
    records the new target, "clear" deletes the key. `rename` (old, new)
    moves the key to the new name (with "keep" also to the new target;
    with "clear" the old entry is deleted). Returns the names whose key was
    cleared (sorted).
    """
    old = _old_providers(old_providers)
    choices = choices if isinstance(choices, dict) else {}
    plan, missing = [], []
    for item in new_providers:
        source = item["name"]
        if rename is not None and item["name"] == rename[1]:
            source = rename[0]
        before = old.get(source.lower())
        if before is None:
            continue
        source = str(before.get("name") or source).strip()
        if not NAME_RE.match(source) or keystore.entry(home, source) is None:
            continue
        moved = source.lower() != item["name"].lower()
        if _provider_target(before) == _provider_target(item):
            if moved:
                plan.append((source, item, "move"))
            continue
        choice = choices.get(item["name"])
        if choice not in ("keep", "clear"):
            missing.append(item["name"])
            continue
        plan.append((source, item, choice))
    if missing:
        raise SettingsError(
            ErrorCode.API_KEY_RETARGET_CONFIRM,
            "the type or baseURL of a provider with a saved key changed: keep or clear the key",
            {"names": ", ".join(sorted(missing))}, status=409)
    cleared = []
    for source, item, action in plan:
        name = item["name"]
        try:
            if action == "clear":
                keystore.delete(home, source)
                cleared.append(name)
            elif source.lower() == name.lower():
                keystore.set_target(home, name, _provider_target(item))
            else:
                found = keystore.entry(home, source)
                target = (_provider_target(item) if action == "keep"
                          else (found["type"], found["baseURL"]))
                keystore.move(home, config, source, name, target)
        except keystore.KeyUnreadable:
            # The old key cannot be read: it stays under the old name (an
            # orphan the user can delete) and the new name has no key.
            continue
        except keystore.KeyStoreError:
            if action == "clear":
                raise SettingsError(
                    ErrorCode.API_KEY_DELETE_FAILED, "could not delete the saved key",
                    status=500) from None
            raise SettingsError(
                ErrorCode.API_KEY_STORE_FAILED, "could not store the API key",
                status=500) from None
    return sorted(cleared)


def save_system_instruction(app, language: str, text) -> None:
    """Sets (text) or removes (None) the override of a language in the
    system_instructions entry of config.json, atomically, and reloads
    app.config. The rest of config.json is kept as is."""
    with LOCK:
        raw = read_raw_config(app.home)
        current = raw.get("system_instructions")
        overrides = dict(current) if isinstance(current, dict) else {}
        if text is None:
            overrides.pop(language, None)
        else:
            overrides[language] = text
        if overrides:
            raw["system_instructions"] = overrides
        else:
            raw.pop("system_instructions", None)
        write_config(app.home, raw)
        new = dict(app.config)
        new["system_instructions"] = overrides
        app.config = new


def save(app, data: dict) -> list:
    """Validates, writes config.json and the lists, and reloads app.config.

    Returns the names of the providers whose stored key was cleared because
    their type or baseURL changed and the body chose "clear".

    The body may carry key_retarget ({provider name: "keep" | "clear"}),
    required for every provider with a saved key whose type or baseURL
    changes (otherwise api_key_retarget_confirm, 409, and nothing is
    written), and renamed ({"from", "to"}): the saved key moves to the new
    name (_retarget_keys).

    The reload replaces the dict (it does not mutate it): a send in
    progress keeps the configuration it started with.
    """
    clean = validate(data)
    with LOCK:
        raw = read_raw_config(app.home)
        # The providers being replaced: config.json on disk, or the loaded
        # config when the file has none yet.
        previous = raw["providers"] if "providers" in raw else (app.config or {}).get("providers")
        rename = _rename_of(data, _old_providers(previous), clean["providers"])
        cleared = _retarget_keys(
            app.home, app.config, previous, clean["providers"],
            data.get("key_retarget"), rename)
        for key in EDITABLE:
            raw[key] = clean[key]
        write_config(app.home, raw)
        _save_list(app.home, "terms.txt", clean["terms"], app.preloaded_terms())
        _save_list(app.home, "user.txt", clean["user"], app.user_names())
        new = dict(app.config)
        for key in EDITABLE:
            new[key] = clean[key]
        app.config = new
    return cleared
