"""Loader of the translation files (codeveil/i18n/<code>.json)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Optional

I18N_DIR = Path(__file__).resolve().parent
DEFAULT_LANGUAGE = "en"
PLACEHOLDER_RE = re.compile(r"\{([A-Za-z0-9_]+)\}")


def available_languages() -> List[dict]:
    """[{"code", "name"}] of every language file, English first."""
    result = []
    for path in sorted(I18N_DIR.glob("*.json")):
        result.append({"code": path.stem, "name": _read(path)["name"] or path.stem})
    result.sort(key=lambda item: item["code"] != DEFAULT_LANGUAGE)
    return result


def _read(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"name": data.get("name", ""), "messages": data.get("messages", {})}


def interpolate(text: str, params: Optional[dict] = None) -> str:
    """Fills {name} placeholders; unknown or null ones stay as they are."""
    def replace(match):
        value = (params or {}).get(match.group(1))
        return match.group(0) if value is None else str(value)
    return PLACEHOLDER_RE.sub(replace, str(text))


def plural_category(count: int) -> str:
    """Plural category used by the UI ("one" for 1, otherwise "other")."""
    return "one" if count == 1 else "other"


class Catalog:
    """A language plus the English fallback."""

    def __init__(self, code: str, name: str, messages: dict, fallback: Optional[dict] = None):
        self.code = code
        self.name = name
        self.messages = messages
        self.fallback = fallback if fallback is not None else {}

    def has(self, key: str) -> bool:
        """True if the ACTIVE language has the key (no English fallback)."""
        return key in self.messages

    def _lookup(self, key: str) -> Optional[str]:
        if key in self.messages:
            return self.messages[key]
        return self.fallback.get(key)

    def t(self, key: str, params: Optional[dict] = None) -> str:
        """Text of `key` with placeholders filled in. With params["count"]
        the plural form "<key>.<category>" is used ("<key>.other" as
        fallback). A missing key returns the key itself."""
        text = None
        count = (params or {}).get("count")
        if isinstance(count, (int, float)) and not isinstance(count, bool):
            text = self._lookup("%s.%s" % (key, plural_category(count)))
            if text is None:
                text = self._lookup(key + ".other")
        if text is None:
            text = self._lookup(key)
        if text is None:
            return key
        return interpolate(text, params)


def load_language(code: str = DEFAULT_LANGUAGE) -> Catalog:
    """Catalog of `code`; an unknown code gives English."""
    english = _read(I18N_DIR / (DEFAULT_LANGUAGE + ".json"))
    path = I18N_DIR / (code + ".json")
    if code == DEFAULT_LANGUAGE or not re.fullmatch(r"[A-Za-z-]+", code) or not path.is_file():
        return Catalog(DEFAULT_LANGUAGE, english["name"], english["messages"])
    data = _read(path)
    return Catalog(code, data["name"] or code, data["messages"], english["messages"])


def web_locales_script() -> str:
    """JavaScript that registers every language in the web runtime
    (web/i18n/i18n.js), generated from the JSON files."""
    lines = []
    for language in available_languages():
        data = _read(I18N_DIR / (language["code"] + ".json"))
        lines.append("registerLocale(%s, %s);" % (
            json.dumps(language["code"]),
            json.dumps({"name": data["name"], "messages": data["messages"]}, ensure_ascii=True),
        ))
    return "\n".join(lines) + "\n"
