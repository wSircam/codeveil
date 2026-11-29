"""Reader for the UI dictionaries (codeveil/i18n/<code>.json)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from codeveil.i18n import I18N_DIR, available_languages

PLACEHOLDER_RE = re.compile(r"\{([A-Za-z0-9_]+)\}")
PLURAL_SUFFIXES = (".zero", ".one", ".two", ".few", ".many", ".other")


def load_locale(code: str) -> dict:
    """{"code", "name", "messages"} of i18n/<code>.json."""
    data = json.loads((Path(I18N_DIR) / ("%s.json" % code)).read_text(encoding="utf-8"))
    return {"code": code, "name": data["name"], "messages": data["messages"]}


def locale_codes() -> list:
    """Codes of the available languages, English first."""
    return [item["code"] for item in available_languages()]


def placeholders(text: str) -> set:
    return set(PLACEHOLDER_RE.findall(text))


def has_key(messages: dict, key: str) -> bool:
    """A key exists directly or as plural forms (<key>.other)."""
    return key in messages or (key + ".other") in messages
