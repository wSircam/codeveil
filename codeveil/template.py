"""API mode templates: system message, rebuild summary and automatic
title instructions.

Every template has a fallback constant with the same text in case the
file is missing. All the texts are ASCII.
"""

from __future__ import annotations

import os

TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")

# Fallback of the API mode system message (templates/system_api.md),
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

# Fallback of the summary instruction of "Rebuild context" with summary
# (templates/summary_api.md).
SUMMARY_API_FALLBACK = (
    "Before continuing, summarize the conversation so far. This summary"
    " will replace the history. Write a concise summary in markdown with:"
    " goal, bugs and findings, decisions, proposed changes (with the"
    " file name), pending items and open questions. Use the same"
    " identifiers exactly as they appear; do not rewrite the complete code."
    " Answer only with the summary."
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


def load_api_system(profile=None) -> str:
    """API mode system message (templates/system_api.md) with the gaps
    filled in according to the chat profile (None: the default)."""
    from .languages import profiles

    profile = profile or profiles.default()
    text = _read_file("system_api.md")
    if text is None or not text.strip():
        text = SYSTEM_API_FALLBACK
    extra = "".join(line + "\n" for line in profile.system_extra)
    text = _fill(text.replace("\r\n", "\n"), {
        "LANGUAGES": profile.system_languages,
        "TAGS": profile.system_tags,
        "EXAMPLE": profile.system_example,
        "EXTENSION": profile.extensions()[0],
        "EXTRA": extra,
    })
    return text.rstrip("\n")


def load_api_summary() -> str:
    """Summary instruction of "Rebuild context" (templates/summary_api.md)."""
    text = _read_file("summary_api.md")
    if text is None or not text.strip():
        text = SUMMARY_API_FALLBACK
    return text.replace("\r\n", "\n").strip()


def load_api_title() -> str:
    """Automatic title instruction (templates/title_api.md)."""
    text = _read_file("title_api.md")
    if text is None or not text.strip():
        text = TITLE_API_FALLBACK
    return text.replace("\r\n", "\n").strip()
