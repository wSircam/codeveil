"""Reader for the UI dictionaries (codeveil/web/i18n/<code>.js), no node needed.

Each dictionary file has the shape

    registerLocale("<code>", {
      name: "<native name>",
      messages: { ...strict JSON object... }
    });

so the messages are read with a regex and json.loads.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from codeveil.web.server import LOCALE_FILES, WEB_DIR

I18N_DIR = Path(WEB_DIR) / "i18n"
LOCALE_RE = re.compile(
    r'registerLocale\(\s*"(?P<code>[A-Za-z-]+)"\s*,\s*\{\s*'
    r'name:\s*"(?P<name>(?:[^"\\]|\\.)*)"\s*,\s*'
    r'messages:\s*(?P<messages>\{.*\})\s*\}\s*\)\s*;',
    re.S,
)
PLACEHOLDER_RE = re.compile(r"\{([A-Za-z0-9_]+)\}")
PLURAL_SUFFIXES = (".zero", ".one", ".two", ".few", ".many", ".other")


def parse_locale(text: str) -> dict:
    """{"code", "name", "messages"} of a dictionary file's text."""
    match = LOCALE_RE.search(text)
    if match is None:
        raise ValueError("not a registerLocale(...) dictionary")
    return {
        "code": match.group("code"),
        "name": json.loads('"%s"' % match.group("name")),
        "messages": json.loads(match.group("messages")),
    }


def load_locale(code: str) -> dict:
    """Parsed dictionary of web/i18n/<code>.js."""
    path = I18N_DIR / ("%s.js" % code)
    return parse_locale(path.read_text(encoding="utf-8"))


def locale_codes() -> list:
    """Codes of the dictionaries the server publishes (STATIC_FILES)."""
    return [Path(name).stem for name in LOCALE_FILES]


def node_prelude() -> list:
    """Paths to load before a page script in a node test: i18n.js and the
    English dictionary (t() then answers in English)."""
    return [str(I18N_DIR / "i18n.js"), str(I18N_DIR / "en.js")]


def placeholders(text: str) -> set:
    return set(PLACEHOLDER_RE.findall(text))


def has_key(messages: dict, key: str) -> bool:
    """A key exists directly or as plural forms (<key>.other)."""
    return key in messages or (key + ".other") in messages
