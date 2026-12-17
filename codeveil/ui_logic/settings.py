"""Settings: client-side validation and save rules.

The service still validates everything in
`codeveil.configuration.settings`; this module only holds the client-side
rules: building the save body from the last confirmed state, applying
one change on top of it, the save queue, the loose-field readers and the
summaries of the provider cards. Strings are returned as `Msg`.
"""

from __future__ import annotations

import math
import re
import threading
from dataclasses import dataclass
from typing import Callable

from ..errors import ErrorCode
from ..providers.client import NAME_RE as PROVIDER_NAME_RE  # same rule as the service
from .messages import Msg, msg

SETTINGS_SECTIONS = ("providers", "network", "chats", "appearance", "privacy", "libraries",
                     "about")
SETTINGS_MIN_SIZE = {"width": 520, "height": 420}
SETTINGS_TEXT_DELAY = 0.8  # seconds an autosaved text area waits after typing

# Loose fields saved when they change: key of the body and how to read it.
LOOSE_FIELDS = (
    {"id": "st-default", "key": "default_model", "kind": "default"},
    {"id": "st-timeout", "key": "timeout", "kind": "number", "min": 1, "max": 3600, "integer": False},
    {"id": "st-archive", "key": "chat_archive_after_days", "kind": "number",
     "min": 1, "max": 3650, "integer": True},
    {"id": "st-delete", "key": "chat_delete_after_archived_days", "kind": "number",
     "min": 1, "max": 3650, "integer": True},
    {"id": "st-autotitle", "key": "auto_title", "kind": "boolean"},
    {"id": "st-terms", "key": "terms", "kind": "lines"},
    {"id": "st-user", "key": "user", "kind": "lines"},
)

REASONING_DISPLAY = (("final", "settings.model.displayFinal"), ("live", "settings.model.displayLive"),
                     ("hidden", "settings.model.displayHidden"))
REASONING_EFFORT = (("default", "settings.model.effortDefault"), ("low", "settings.model.effortLow"),
                    ("medium", "settings.model.effortMedium"), ("high", "settings.model.effortHigh"))


def empty_if_none(value):
    """None becomes "" (emptyIfNull)."""
    return "" if value is None else value


# ---------------------------------------------------------------------------
# Save body and changes
# ---------------------------------------------------------------------------

def model_for_body(model: dict) -> dict:
    """Model as it travels in the settings save (modelForBody)."""
    return {
        "id": model.get("id"),
        "name": model.get("name") or model.get("id"),
        "reasoning_display": model.get("reasoning_display") or "final",
        "reasoning_effort": model.get("reasoning_effort") or "default",
    }


def body_from_confirmed(confirmed) -> dict:
    """Body of the save from the state the service last returned
    (bodyFromConfirmed). It never includes API keys. Returns a new
    structure; `confirmed` is not modified."""
    c = confirmed or {}
    fallback = c.get("default_model")
    return {
        "providers": [{
            "name": p.get("name"),
            "type": p.get("type"),
            "baseURL": p.get("baseURL"),
            "models": [model_for_body(m) for m in p.get("models") or []],
            "max_tokens": empty_if_none(p.get("max_tokens")),
            "timeout": empty_if_none(p.get("timeout")),
            "stream": p.get("stream") is not False,
        } for p in c.get("providers") or []],
        "default_model": {"provider": fallback["provider"], "model": fallback.get("model") or ""}
        if fallback and fallback.get("provider") else None,
        "timeout": empty_if_none(c.get("timeout")),
        "chat_archive_after_days": empty_if_none(c.get("chat_archive_after_days")),
        "chat_delete_after_archived_days": empty_if_none(c.get("chat_delete_after_archived_days")),
        "auto_title": c.get("auto_title") is not False,
        "terms": list(c.get("terms") or []),
        "user": list(c.get("user") or []),
    }


def provider_index(body, name) -> int:
    """Index of the provider with that name in the body, or -1."""
    for index, provider in enumerate(body["providers"]):
        if provider["name"] == name:
            return index
    return -1


def model_index(provider, model_id) -> int:
    """Index of the model with that id in the provider, or -1."""
    for index, model in enumerate(provider["models"]):
        if model["id"] == model_id:
            return index
    return -1


def _change_provider(body, change):
    data = change["data"]
    new = {"name": data.get("name"), "type": data.get("type"), "baseURL": data.get("baseURL"),
           "max_tokens": data.get("max_tokens"), "timeout": data.get("timeout"),
           "stream": data.get("stream") is not False}
    original = change.get("original")
    if not original:
        new["models"] = list(data.get("models") or [])
        body["providers"].append(new)
        return None
    index = provider_index(body, original)
    if index < 0:
        return msg("settings.providerGone")
    new["models"] = body["providers"][index]["models"]
    body["providers"][index] = new
    if data.get("name") != original:
        # The service moves the saved key to the new name.
        body["renamed"] = {"from": original, "to": data.get("name")}
    fallback = body["default_model"]
    if fallback and fallback["provider"] == original:
        fallback["provider"] = data.get("name")
    return None


def _change_remove_provider(body, change):
    index = provider_index(body, change["name"])
    if index < 0:
        return msg("settings.providerGone")
    del body["providers"][index]
    return None


def _change_model(body, change):
    index = provider_index(body, change["provider"])
    if index < 0:
        return msg("settings.providerGone")
    models = body["providers"][index]["models"]
    model = change["model"]
    added = model_for_body(model)
    original = change.get("original")
    if not original:
        models.append(added)
        return None
    position = model_index(body["providers"][index], original)
    if position < 0:
        return msg("settings.modelGone")
    models[position] = added
    fallback = body["default_model"]
    if fallback and fallback["provider"] == change["provider"] and fallback["model"] == original:
        fallback["model"] = model.get("id")
    return None


def _change_remove_model(body, change):
    index = provider_index(body, change["provider"])
    if index < 0:
        return msg("settings.providerGone")
    provider = body["providers"][index]
    position = model_index(provider, change["id"])
    if position < 0:
        return msg("settings.modelGone")
    if len(provider["models"]) <= 1:
        return msg("settings.onlyModel")
    del provider["models"][position]
    return None


def _change_field(body, change):
    body[change["field"]] = change["value"]
    return None


APPLY_CHANGE = {
    "provider": _change_provider,
    "remove-provider": _change_remove_provider,
    "model": _change_model,
    "remove-model": _change_remove_model,
    "field": _change_field,
}


def check_default(body) -> Msg | None:
    """If the default model no longer exists in the body, it is set to None
    (the first in the list is used, and the service would reject the save
    otherwise) and the notice to show is returned (checkDefault)."""
    default = body["default_model"]
    if not default:
        return None
    for provider in body["providers"]:
        if provider["name"] == default["provider"] and any(
                m["id"] == default["model"] for m in provider["models"]):
            return None
    body["default_model"] = None
    return msg("settings.defaultGone", provider=default["provider"], model=default["model"])


@dataclass
class Plan:
    """Result of apply_settings_change: the body to send and an optional
    notice, or an error Msg."""

    body: dict | None = None
    notice: Msg | None = None
    error: Msg | None = None


def apply_settings_change(confirmed, change) -> Plan:
    """Confirmed state + exactly one change -> Plan (applySettingsChange).
    Change types: provider, remove-provider, model, remove-model, field.
    Does not modify `confirmed`."""
    body = body_from_confirmed(confirmed)
    apply = APPLY_CHANGE.get((change or {}).get("type"))
    if apply is None:
        return Plan(error=msg("settings.unknownChange"))
    error = apply(body, change)
    if error:
        return Plan(error=error)
    return Plan(body=body, notice=check_default(body))


class SaveError(Exception):
    """A change that could not be saved. `message` is a Msg for local
    errors; `error` carries the service error object when there is one."""

    def __init__(self, message, error=None):
        super().__init__(str(message))
        self.message = message
        self.error = error


class SaveQueue:
    """Save queue: one save at a time, each change applied on top of the
    latest state confirmed by the service (saveSettingsChange / runSave).

    `send(body)` posts the body and returns the service answer
    {"settings": ..., "keys_cleared": [...]} (it may raise). Because the
    change is applied when it is sent, not when it is queued, two saves in
    a row never overwrite each other. A failed save does not block the
    next ones.

    When the service answers api_key_retarget_confirm (a provider with a
    saved key changes type or baseURL), save returns a pending
    confirmation instead of raising; the caller asks the user and resends
    the change with with_retarget_choice(change, confirm, "keep" | "clear").
    """

    def __init__(self, confirmed, send: Callable[[dict], dict]):
        self.confirmed = confirmed
        self._send = send
        self._lock = threading.Lock()

    def save(self, change) -> dict:
        """Runs the change; returns {"notice": [Msg, ...]} (the notices to
        show, in order) or {"notice": [], "confirm": {"names": [...]}} when
        the key choice is needed. Raises SaveError."""
        with self._lock:
            plan = apply_settings_change(self.confirmed, change)
            if plan.error:
                raise SaveError(plan.error)
            if change.get("key_retarget"):
                plan.body["key_retarget"] = dict(change["key_retarget"])
            try:
                data = self._send(plan.body)
            except Exception as error:  # noqa: BLE001 - only the confirm code is handled
                confirm = retarget_confirmation(error)
                if confirm is None:
                    raise
                return {"notice": [], "confirm": confirm}
            self.confirmed = data["settings"]
            notices = [plan.notice] if plan.notice else []
            cleared = data.get("keys_cleared") or []
            if cleared:
                notices.append(msg("settings.key.clearedOnChange", names=", ".join(cleared)))
            return {"notice": notices}


RETARGET_CHOICES = ("keep", "clear")


def retarget_confirmation(error):
    """{"names": [...]} when a save error asks to keep or clear the saved key
    of providers whose type or baseURL changed; None for any other error."""
    code = getattr(error, "code", None)
    params = getattr(error, "params", None)
    if isinstance(error, dict):
        code, params = error.get("code"), error.get("params")
    if code != ErrorCode.API_KEY_RETARGET_CONFIRM:
        return None
    names = (params or {}).get("names") or ""
    if isinstance(names, str):
        names = [name.strip() for name in names.split(",") if name.strip()]
    return {"names": [str(name) for name in names]}


def with_retarget_choice(change: dict, confirm: dict, choice: str) -> dict:
    """The change to resend after the user chose "keep" or "clear"."""
    if choice not in RETARGET_CHOICES:
        raise ValueError("choice must be keep or clear")
    resent = dict(change)
    resent["key_retarget"] = {name: choice for name in confirm.get("names") or []}
    return resent


# ---------------------------------------------------------------------------
# Loose fields
# ---------------------------------------------------------------------------

def text_lines(text) -> list:
    """Trimmed non-empty lines (textLines)."""
    return [line.strip() for line in str(text or "").split("\n") if line.strip()]


def read_field_value(definition: dict, text) -> dict:
    """Value of a loose field from what was typed: {"value": ...} or
    {"error": Msg} (readFieldValue). `definition` is one of LOOSE_FIELDS."""
    kind = definition["kind"]
    if kind == "lines":
        return {"value": text_lines(text)}
    if kind == "default":
        text = text or ""
        cut = text.find("\x00")
        if not text or cut < 0:
            return {"value": None}
        return {"value": {"provider": text[:cut], "model": text[cut + 1:]}}
    clean = str(text or "").strip()
    limits = {"min": definition["min"], "max": definition["max"]}
    if not clean:
        return {"error": msg("settings.numberRequired", **limits)}
    if not re.fullmatch(r"[0-9]+(\.[0-9]+)?", clean):
        return {"error": msg("settings.numberInvalid", **limits)}
    number = float(clean)
    if definition.get("integer") and number != int(number):
        return {"error": msg("settings.integerRequired", **limits)}
    if number < definition["min"] or number > definition["max"]:
        return {"error": msg("settings.outOfRange", **limits)}
    return {"value": int(number) if number == int(number) else number}


def confirmed_field_value(confirmed, definition: dict):
    """Confirmed value of a loose field, comparable with read_field_value
    (confirmedFieldValue)."""
    value = (confirmed or {}).get(definition["key"])
    kind = definition["kind"]
    if kind == "lines":
        return list(value or [])
    if kind == "boolean":
        return value is not False
    if kind == "default":
        if value and value.get("provider"):
            return {"provider": value["provider"], "model": value.get("model") or ""}
        return None
    if value is None or value == "":
        return None
    number = float(value)
    return int(number) if number == int(number) else number


def field_needs_save(definition: dict, value, confirmed) -> bool:
    """True if the typed value is valid and differs from the confirmed one
    (the comparison of autosaveField)."""
    return value != confirmed_field_value(confirmed, definition)


# ---------------------------------------------------------------------------
# Provider and model cards
# ---------------------------------------------------------------------------

KEY_STATUSES = ("saved", "not_configured", "unreadable", "target_changed")
KEY_STORAGES = ("keyring", "file")


def key_status_value(status) -> str:
    """A key status from the service; anything unknown is "not_configured"."""
    return status if status in KEY_STATUSES else "not_configured"


def key_storage_value(storage) -> str:
    """"keyring", "file" or "" (unknown or not configured)."""
    return storage if storage in KEY_STORAGES else ""


def key_placeholder_key(status):
    """Dictionary key of the API key field placeholder, or None (keyPlaceholder)."""
    if status == "saved":
        return "settings.key.placeholderSaved"
    return None


def url_host(url) -> str:
    """Lowercase host of a baseURL; without a scheme the text as is (urlHost)."""
    text = str(url or "").strip()
    match = re.match(r"^[a-z][a-z0-9+.-]*://(\[[^\]]*\]|[^/?#:]+)", text, re.I)
    return match.group(1).lower() if match else text


def provider_rows(provider: dict) -> list:
    """Rows of a provider summary (providerRows): [{id, label: Msg, values,
    status}]. `values` are the text lines (one per model for "models");
    `status` (a key status: saved, not_configured, unreadable or
    target_changed) is only set on the key row, whose single value is a Msg."""
    key = provider.get("key") or {}
    status = key_status_value(key.get("status"))
    if status == "saved":
        key_text = msg("settings.provider.keyConfigured")
    elif status == "not_configured":
        key_text = msg("settings.provider.noKey")
    else:
        key_text = msg("settings.key.status." + status)
    models = [m.get("name") or m.get("id") or "" for m in provider.get("models") or []]
    return [
        {"id": "type", "label": msg("settings.provider.type"),
         "values": [msg("settings.provider.typeAnthropic" if provider.get("type") == "anthropic"
                        else "settings.provider.typeOpenai")]},
        {"id": "url", "label": msg("settings.provider.rowUrl"), "values": [provider.get("baseURL") or ""]},
        {"id": "models", "label": msg("settings.model.title"), "values": models},
        {"id": "key", "label": msg("settings.key.title"), "values": [key_text], "status": status},
    ]


def model_summary(model: dict) -> list:
    """Parts of a model summary (modelSummary): [name (if it differs), id,
    live/hidden Msg, effort Msg]; the first two are plain text."""
    model_id = model.get("id") or ""
    parts = []
    if model.get("name") and model["name"] != model_id:
        parts.append(model["name"])
    parts.append(model_id)
    if model.get("reasoning_display") == "live":
        parts.append(msg("settings.model.summaryLive"))
    if model.get("reasoning_display") == "hidden":
        parts.append(msg("settings.model.summaryHidden"))
    effort = model.get("reasoning_effort")
    if effort and effort != "default":
        parts.append(msg("settings.model.summaryEffort", effort=msg("settings.model.effort." + effort)))
    return parts


def validate_provider_local(data: dict, others, is_new: bool):
    """Local error of a provider card: {"message": Msg, "field": id} or None
    (validateProviderLocal). `others` are the names of the other saved
    providers. The service repeats and extends these checks."""
    name = data.get("name") or ""
    if not PROVIDER_NAME_RE.match(name):
        return {"message": msg("settings.provider.invalidName"), "field": "st-name"}
    if any(str(other).lower() == name.lower() for other in others or []):
        return {"message": msg("settings.provider.duplicateName"), "field": "st-name"}
    if not data.get("baseURL"):
        return {"message": msg("settings.provider.urlRequired"), "field": "st-url"}
    if is_new:
        models = data.get("models") or []
        if not (models[0] if models else {}).get("id"):
            return {"message": msg("settings.provider.firstModelRequired"), "field": "st-model-id"}
    return None


def validate_model_local(model: dict, other_ids):
    """Local error of a model row: {"message": Msg, "field": id} or None
    (validateModelLocal)."""
    if not model.get("id"):
        return {"message": msg("settings.model.idRequired"), "field": "st-model-id"}
    if model["id"] in (other_ids or []):
        return {"message": msg("settings.model.duplicateId"), "field": "st-model-id"}
    return None


FIELD_PART_CLASSES = {
    "model id": "st-model-id", "display name": "st-model-name", "max_tokens": "st-max-tokens",
    "timeout": "st-provider-timeout", "baseURL": "st-url",
}
CODE_FIELD_CLASSES = {
    "models_required": "st-model-id", "duplicate_model_id": "st-model-id",
    "invalid_reasoning_display": "st-model-display", "invalid_reasoning_effort": "st-model-effort",
    "anthropic_base_url_no_v1": "st-url", "invalid_base_url": "st-url",
    "base_url_requires_https": "st-url", "invalid_provider_type": "st-type",
    "invalid_provider_name": "st-name", "duplicate_provider_name": "st-name",
}


def provider_error_field(error):
    """Field of a provider card that a service error ({code, params}) points
    to; None if not recognized (providerErrorField)."""
    if not error or not error.get("code"):
        return None
    field = (error.get("params") or {}).get("field") or ""
    parts = str(field).split(", ")
    last = parts[-1] if len(parts) > 1 else ""
    if last in FIELD_PART_CLASSES:
        return FIELD_PART_CLASSES[last]
    return CODE_FIELD_CLASSES.get(error["code"])


# ---------------------------------------------------------------------------
# Navigation and errors
# ---------------------------------------------------------------------------

def valid_settings_size(saved, window_width, window_height):
    """Saved dialog size fitted to the current window, or None
    (validSettingsSize)."""
    if not isinstance(saved, dict) or not all(
            isinstance(saved.get(k), (int, float)) and not isinstance(saved.get(k), bool)
            for k in ("width", "height")):
        return None
    max_width = window_width - 16
    max_height = window_height - 16
    if max_width < SETTINGS_MIN_SIZE["width"] or max_height < SETTINGS_MIN_SIZE["height"]:
        return None
    return {
        "width": _js_round(min(max(saved["width"], SETTINGS_MIN_SIZE["width"]), max_width)),
        "height": _js_round(min(max(saved["height"], SETTINGS_MIN_SIZE["height"]), max_height)),
    }


def _js_round(value) -> int:
    return math.floor(value + 0.5)


def next_section(current: int, total: int, key: str):
    """Tab index that `key` leads to (circular arrows, Home/End); None if the
    key does not navigate (nextSection)."""
    if key in ("ArrowRight", "ArrowDown"):
        return (current + 1) % total
    if key in ("ArrowLeft", "ArrowUp"):
        return (current + total - 1) % total
    if key == "Home":
        return 0
    if key == "End":
        return total - 1
    return None


FIELD_SECTIONS = {
    "days to archive": ("chats", "st-archive"),
    "days to delete archived chats": ("chats", "st-delete"),
    "global timeout": ("network", "st-timeout"),
    "sensitive terms": ("privacy", "st-terms"),
    "personal names": ("privacy", "st-user"),
}
DEFAULT_MODEL_CODES = ("invalid_default_model", "default_model_not_configured")
PROVIDER_CODES = (
    "invalid_providers_list", "duplicate_provider_name", "models_required", "too_many_models",
    "invalid_model", "duplicate_model_id", "invalid_reasoning_display", "invalid_reasoning_effort",
    "invalid_provider_format", "invalid_provider_name", "invalid_provider_type",
    "anthropic_base_url_no_v1", "invalid_base_url", "base_url_requires_https",
)


def section_for_error(error):
    """Section and control of a service validation error ({code, params}):
    {"section": ..., "field": id or None} or None (sectionForError). For
    providers the field is None (the card is looked up)."""
    if not error or not error.get("code"):
        return None
    params = error.get("params") or {}
    field = params.get("field") if isinstance(params.get("field"), str) else ""
    if field in FIELD_SECTIONS:
        section, control = FIELD_SECTIONS[field]
        return {"section": section, "field": control}
    if error["code"] in DEFAULT_MODEL_CODES:
        return {"section": "network", "field": "st-default"}
    if params.get("provider") or field.startswith("provider ") or error["code"] in PROVIDER_CODES:
        return {"section": "providers", "field": None}
    return None


def days_note_params(archive_text, delete_text) -> dict:
    """Params of `settings.chats.daysNote` from the typed values; empty
    fields show the defaults 7 and 30 (paintDaysNote)."""
    return {"archive": str(archive_text).strip() or "7", "delete": str(delete_text).strip() or "30"}
