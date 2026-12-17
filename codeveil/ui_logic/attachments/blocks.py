"""Language of each AI code block: the options of its selector and its
state."""

from __future__ import annotations

from ..messages import msg
from .language_options import entry_by_id, language_of_name, unit_msg, valid_variant

# Sources of a block's language (chat.response.block_language): the ones
# guessed for the user show the "auto" tag; "none" is plain text with a
# warning.
AUTO_SOURCES = ("lexer", "single")
UNKNOWN_SOURCE = "none"


def chat_units(blocks, entries) -> list:
    """(language id, variant id) of the chat's non-deleted blocks, without
    repeats, sorted by (language id, variant id)."""
    units = set()
    for block in blocks or []:
        if block.get("deleted"):
            continue
        entry = language_of_name(block.get("filename_real"), entries)
        if entry is not None:
            variant = str(block.get("variant") or "")
            units.add((entry["id"], variant if valid_variant(entry, variant) else ""))
    return sorted(units)


def block_language_options(blocks, entries) -> dict:
    """Options of the "Language [variant]" selector of an AI code block:
    {"items": [{"language", "variant", "label": Msg}], "dividers": [index of
    the first item of each group after the first]}. Groups: the chat's
    units; the other registered languages and their variants
    (alphabetical); Plain text (language "")."""
    used = chat_units(blocks, entries)
    every = []
    for entry in entries:
        every.append((entry["id"], ""))
        every.extend((entry["id"], variant["id"]) for variant in entry["variants"])
    rest = sorted(unit for unit in every if unit not in used)
    items, dividers = [], []

    def add(units):
        if items and units:
            dividers.append(len(items))
        for language_id, variant_id in units:
            entry = entry_by_id(entries, language_id)
            items.append({"language": language_id, "variant": variant_id,
                          "label": unit_msg(entry, variant_id)})

    add(used)
    add(rest)
    dividers.append(len(items))
    items.append({"language": "", "variant": "", "label": msg("timeline.plainText")})
    return {"items": items, "dividers": dividers}


def block_language_state(segment, entries) -> dict:
    """Language of an AI code block for its header, from the response
    segment (chat.response.block_language): {language ("" plain text),
    variant, source, auto (show the "auto" tag: guessed for the user or a
    detected variant), unknown (no language fit: plain text with a
    warning)}."""
    source = str(segment.get("source") or "")
    language = str(segment.get("language") or "")
    entry = entry_by_id(entries, language)
    variant = str(segment.get("variant") or "")
    if entry is None or not valid_variant(entry, variant):
        variant = ""
    if entry is None:
        language = ""
    return {
        "language": language,
        "variant": variant,
        "source": source,
        "auto": source in AUTO_SOURCES or (bool(variant) and bool(segment.get("variant_auto"))),
        "unknown": source == UNKNOWN_SOURCE,
    }
