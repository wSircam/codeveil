"""API mode templates: system message and automatic title instructions.

The system message default is the i18n message prompt.systemApi; the
title instruction is templates/title_api.md. Each has a fallback constant
with the same text in case the source is missing. All the texts are ASCII.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from ..configuration.config import load_config

TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates")

# i18n key of the default API mode system message of each language.
SYSTEM_API_KEY = "prompt.systemApi"

# Fallback of the API mode system message (used when the i18n key is missing),
# with the same gaps as the template (filled in according to the profile).
SYSTEM_API_FALLBACK = (
    "You are a programming assistant that works with obfuscated code."
    " This chat is about {{LANGUAGES}}. Names are aliases (Cls1, fn1,"
    " prop1, CONST_1, STR_1, TERM_1): use them exactly as they are.\n{{EXTRA}}Every new"
    " name, id or resource starts with NEW_ (for example {{EXAMPLE}})."
    " Answer in markdown and put code in ``` blocks with the correct"
    " language ({{TAGS}}); if it is a file, write before it File:"
    " <alias name>, for example File: Cls1{{EXTENSION}}."
)

# Fallback of the automatic title instruction of a new chat
# (templates/title_api.md).
TITLE_API_FALLBACK = (
    "Write a short title (3 to 6 words, in the language of the message,"
    " a single line, without quotes or markdown) for a conversation that"
    " starts with the message below. Use the identifiers exactly as they"
    " appear. Answer only with the title."
)

def _read_file(name: str):
    """Reads a template file; None if it does not exist."""
    path = os.path.join(TEMPLATE_DIR, name)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return None


def _fill(text: str, replacements: dict) -> str:
    """Replaces {{X}} keys in a fixed order."""
    for key, value in replacements.items():
        text = text.replace("{{%s}}" % key, value)
    return text


DEFAULT_LANGUAGE = "en"
PLACEHOLDER = re.compile(r"\{\{[A-Z]+\}\}")


def normalize_language(language) -> str:
    """The language code if it has a safe shape, else English."""
    code = str(language or "").strip().lower()
    return code if re.fullmatch(r"[a-z]{2,8}(-[a-z0-9]{2,8})?", code) else DEFAULT_LANGUAGE


def default_system_text(language=None) -> str:
    """Default system message template of a language (the i18n message
    prompt.systemApi; English when the language has none of its own), with
    the {{X}} gaps still in it."""
    from ..i18n import load_language

    text = load_language(normalize_language(language)).raw(SYSTEM_API_KEY)
    if text is None or not text.strip():
        text = SYSTEM_API_FALLBACK
    return text.replace("\r\n", "\n")


def custom_system_text(home, language):
    """The user's override of a language (config.json, key
    system_instructions); None if there is none (or it is empty)."""
    if not home:
        return None
    overrides = load_config(Path(str(home))).get("system_instructions")
    if not isinstance(overrides, dict):
        return None
    text = overrides.get(normalize_language(language))
    if not isinstance(text, str) or not text.strip():
        return None
    return text.replace("\r\n", "\n")


def missing_placeholders(language, text) -> list:
    """Gaps of the default template that `text` does not have."""
    wanted = PLACEHOLDER.findall(default_system_text(language))
    found = set(PLACEHOLDER.findall(text or ""))
    return [item for item in dict.fromkeys(wanted) if item not in found]


def load_api_system(profile=None, language=None, home=None) -> str:
    """API mode system message (the i18n default of the language, or the
    override in config.json of `home`) with the gaps filled in
    according to the chat profile (None: the default)."""
    from ..languages import profiles

    profile = profile or profiles.default()
    text = custom_system_text(home, language)
    if text is None:
        text = default_system_text(language)
    extra = "".join(line + "\n" for line in profile.system_extra)
    text = _fill(text.replace("\r\n", "\n"), {
        "LANGUAGES": profile.system_languages,
        "TAGS": profile.system_tags,
        "EXAMPLE": profile.system_example,
        "EXTENSION": profile.extensions()[0],
        "EXTRA": extra,
    })
    return text.rstrip("\n")


def load_api_title() -> str:
    """Automatic title instruction (templates/title_api.md)."""
    text = _read_file("title_api.md")
    if text is None or not text.strip():
        text = TITLE_API_FALLBACK
    return text.replace("\r\n", "\n").strip()
