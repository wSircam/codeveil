"""How a service error object is shown (one formatter for every front end).

A service error is ``{"code", "message", "params"?, "status"?}``. It becomes
a display message, a plain dict that does not depend on the language:

    {"key": ..., "params": {...}}                 translated by the UI
    {"key": ..., "params": {...}, "verbatim": t}  label + text kept as is
    {"key": "", "params": {}, "verbatim": t}      text kept as is

A param value may itself be such a dict (translate the inner one first).

Rules (same as the old web UI, ``errorMessage`` and ``localizeParams``):

* An error from the AI provider keeps its message VERBATIM after a
  translated label (``error.provider`` / ``error.providerNoStatus``).
* Any other code uses ``errors.<code>`` when every placeholder can be
  filled; otherwise the service's own (English) message is shown as is,
  and ``error.unknown`` when there is none.
* The ``field``, ``kind`` and ``provider`` params are service labels such as
  "global timeout" or "provider foo, max_tokens": each comma-separated part
  is translated through ``labels.*`` (unknown parts stay as they are).
* A ``reason_code`` param adds a translated ``reason`` param
  (``errors.<reason_code>``).

Key existence is checked in the English catalog: every language has the
same keys and placeholders (tests/repo_checks/test_i18n.py).
"""

from __future__ import annotations

import re
from typing import Optional

from ..i18n import load_language
from ..i18n.catalog import PLACEHOLDER_RE, interpolate

PROVIDER_ERROR = "provider_error"
LABEL_PARAMS = ("field", "kind", "provider")

_ENGLISH = None
_PROVIDER_LABEL = re.compile(r"^provider (.+)$")


def _english():
    global _ENGLISH
    if _ENGLISH is None:
        _ENGLISH = load_language("en")
    return _ENGLISH


def _has(key: str) -> bool:
    return _english().has(key)


def label_key(text) -> str:
    """Slug of a service label for its dictionary key
    ("global timeout" -> "global_timeout")."""
    return re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")


def _label_part(part: str):
    provider = _PROVIDER_LABEL.match(part)
    if provider:
        return {"key": "labels.provider", "params": {"name": provider.group(1)}}
    key = "labels." + label_key(part)
    return {"key": key, "params": {}} if _has(key) else part


def localize_label(text):
    """A service label as a display message: each ", " separated part is
    looked up in labels.* (parts are joined with labels.join); a label with
    no known part stays a plain string."""
    parts = [_label_part(part) for part in str(text).split(", ")]
    if all(isinstance(part, str) for part in parts):
        return str(text)
    result = parts[-1]
    for part in reversed(parts[:-1]):
        result = {"key": "labels.join", "params": {"first": part, "rest": result}}
    return result


def localize_params(params) -> dict:
    """Params of an error with its labels and reason made translatable."""
    result = {}
    for name, value in dict(params or {}).items():
        result[name] = localize_label(value) if name in LABEL_PARAMS and isinstance(value, str) \
            else value
    reason_code = result.get("reason_code")
    if reason_code:
        key = "errors.%s" % reason_code
        if _has(key):
            result["reason"] = {"key": key, "params": {}}
    return result


def error_display(error) -> Optional[dict]:
    """Display message of a service error object (None for no error).
    A plain string is shown as is."""
    if not error:
        return None
    if isinstance(error, str):
        return {"key": "", "params": {}, "verbatim": error}
    if not isinstance(error, dict):
        return {"key": "error.unknown", "params": {}}
    code = str(error.get("code") or "")
    message = str(error.get("message") or "")
    params = dict(error.get("params") or {})
    if code == PROVIDER_ERROR:
        status = error.get("status", params.get("status"))
        if status is None:
            return {"key": "error.providerNoStatus", "params": {}, "verbatim": message}
        return {"key": "error.provider", "params": {"status": status}, "verbatim": message}
    key = "errors." + code
    if code and _has(key):
        shown = localize_params(params)
        if not PLACEHOLDER_RE.search(interpolate(_english().messages[key], shown)):
            return {"key": key, "params": shown}
    if message:
        return {"key": "", "params": {}, "verbatim": message}
    return {"key": "error.unknown", "params": {}}


def display_text(catalog, message) -> str:
    """Translated text of a display message (nested params translated
    first, "verbatim" appended untranslated) with a Catalog."""
    if not isinstance(message, dict):
        return "" if message is None else str(message)
    params = {}
    for name, value in (message.get("params") or {}).items():
        if isinstance(value, dict) and ("key" in value or "verbatim" in value):
            value = display_text(catalog, value)
        params[name] = value
    key = message.get("key") or ""
    text = catalog.t(key, params) if key else ""
    verbatim = message.get("verbatim") or ""
    if verbatim:
        text = text + " " + verbatim if text else verbatim
    return text


def error_text(catalog, error) -> str:
    """Translated text of a service error object ("" for no error)."""
    return display_text(catalog, error_display(error))


def is_retryable(report, forced: bool) -> bool:
    """False when the send was rejected for leaks and not forced: sending
    the same content again would be rejected again, only Edit helps."""
    return forced or not (report or {}).get("errors")


__all__ = [
    "LABEL_PARAMS",
    "display_text",
    "error_display",
    "error_text",
    "is_retryable",
    "label_key",
    "localize_label",
    "localize_params",
]
