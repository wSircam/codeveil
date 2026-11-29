"""Reader for the UI dictionaries (codeveil/i18n/<code>.json), no node needed."""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

from codeveil.i18n import I18N_DIR, available_languages
from codeveil.web.server import WEB_DIR

PLACEHOLDER_RE = re.compile(r"\{([A-Za-z0-9_]+)\}")
PLURAL_SUFFIXES = (".zero", ".one", ".two", ".few", ".many", ".other")


def load_locale(code: str) -> dict:
    """{"code", "name", "messages"} of i18n/<code>.json."""
    data = json.loads((Path(I18N_DIR) / ("%s.json" % code)).read_text(encoding="utf-8"))
    return {"code": code, "name": data["name"], "messages": data["messages"]}


def locale_codes() -> list:
    """Codes of the available languages, English first."""
    return [item["code"] for item in available_languages()]


def node_prelude() -> list:
    """Paths to load before a page script in a node test: i18n.js and a
    script registering the English dictionary (t() then answers in English)."""
    path = os.path.join(tempfile.gettempdir(), "codeveil_test_locale_en.js")
    english = load_locale("en")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("registerLocale(%s, %s);" % (
            json.dumps("en"),
            json.dumps({"name": english["name"], "messages": english["messages"]})))
    return [str(Path(WEB_DIR) / "i18n" / "i18n.js"), path]


def placeholders(text: str) -> set:
    return set(PLACEHOLDER_RE.findall(text))


def has_key(messages: dict, key: str) -> bool:
    """A key exists directly or as plural forms (<key>.other)."""
    return key in messages or (key + ".other") in messages
