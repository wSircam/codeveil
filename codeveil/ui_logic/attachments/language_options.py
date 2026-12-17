"""Languages and variants a snippet can take, and in which order the
composer offers them (most used in the chat first)."""

from __future__ import annotations

from ... import languages as _languages
from ..messages import Msg, msg
from .common import ATTACHMENT_LIMITS, count_lines, display_name, extension_of

# Display-name keys of languages and variants: language.<id>,
# variant.<language>.<id>, variant.generic and language.withVariant. They
# are data (built here, translated by the UI), never literal msg() keys.
GENERIC_VARIANT_KEY = "variant.generic"
WITH_VARIANT_KEY = "language.withVariant"

# Above either limit the snippet dialog shows a virtualized read-only line
# view instead of a text area (the same limits that leave a file unchecked
# in the selection dialog).
LARGE_LINES = ATTACHMENT_LIMITS["warn_lines"]
LARGE_BYTES = ATTACHMENT_LIMITS["warn_bytes"]


def language_entries(config_languages=None) -> list:
    """Languages offered by the UI: [{id, name_key, extensions, tag,
    variants: [{id, name_key}]}], sorted by id. From
    config_json()["languages"] (LanguageView); without it (a bridge with
    no config at hand) the same view of the language registry."""
    source = list(config_languages or []) or _languages.for_config()
    entries = []
    for item in source:
        identifier = str(item.get("id") or "")
        if not identifier:
            continue
        entries.append({
            "id": identifier,
            "name_key": item.get("name_key") or "language." + identifier,
            "extensions": [str(ext).lower() for ext in item.get("extensions") or ()],
            "tag": str(item.get("tag") or ""),
            "variants": [{"id": str(v.get("id")),
                          "name_key": v.get("name_key") or "variant.%s.%s" % (identifier, v.get("id"))}
                         for v in item.get("variants") or ()],
        })
    entries.sort(key=lambda entry: entry["id"])
    return entries


def all_extensions(entries) -> list:
    """Every extension of the given languages, alphabetical."""
    return sorted({ext for entry in entries for ext in entry["extensions"]})


def entry_by_id(entries, language_id):
    """Language entry with that id, or None."""
    for entry in entries:
        if entry["id"] == language_id:
            return entry
    return None


def language_of_name(name, entries):
    """Language entry of a file name's extension, or None: the extension
    decides the language (never the content)."""
    ext = extension_of(name)
    if not ext:
        return None
    for entry in entries:
        if ext in entry["extensions"]:
            return entry
    return None


def order_by_usage(items, usage, key=None) -> tuple:
    """(used, rest): `used` are the items with usage > 0 in this chat, most
    used first (ties alphabetical); `rest` the others, alphabetical. A new
    chat (nothing used) gives ([], all items alphabetical). `key` gives the
    usage and sort key of an item (the item itself by default)."""
    key = key or (lambda item: item)
    ordered = sorted(items, key=lambda item: str(key(item)).lower())
    used = [item for item in ordered if usage.get(key(item), 0) > 0]
    used.sort(key=lambda item: -usage.get(key(item), 0))  # stable: ties stay alphabetical
    rest = [item for item in ordered if usage.get(key(item), 0) <= 0]
    return used, rest


def usage_by_extension(blocks, fragments) -> dict:
    """How many times each extension is used in the chat: non-deleted
    blocks (`filename_real`) and pending snippets (usageByExtension)."""
    usage = {}
    for name in _chat_names(blocks, fragments):
        ext = extension_of(name)
        if ext:
            usage[ext] = usage.get(ext, 0) + 1
    return usage


def usage_by_language(blocks, fragments, entries) -> dict:
    """How many blocks and pending snippets of the chat use each language."""
    usage = {}
    for name in _chat_names(blocks, fragments):
        entry = language_of_name(name, entries)
        if entry is not None:
            usage[entry["id"]] = usage.get(entry["id"], 0) + 1
    return usage


def _chat_names(blocks, fragments) -> list:
    names = [b.get("filename_real") for b in blocks or [] if not b.get("deleted")]
    return names + [f.get("filename") for f in fragments or []]


def supported_extensions(entries, blocks=None, fragments=None) -> list:
    """Extensions for the file dialog filter: the ones used in this chat
    first (most used first), then the rest alphabetical."""
    used, rest = order_by_usage(all_extensions(entries), usage_by_extension(blocks, fragments))
    return used + rest


def language_options(entries, blocks=None, fragments=None) -> dict:
    """Language combo of the snippet dialog: {"items": entries in order,
    "divider": index of the first unused item when there are used and
    unused ones, else -1}."""
    used, rest = order_by_usage(entries, usage_by_language(blocks, fragments, entries),
                                key=lambda entry: entry["id"])
    divider = len(used) if used and rest else -1
    return {"items": used + rest, "divider": divider}


def last_language(blocks, fragments, entries) -> str:
    """Language id of the last snippet added in this chat: the last pending
    snippet, else the last non-deleted block; "" in a new chat."""
    names = _chat_names(blocks, fragments)
    for name in reversed(names):
        entry = language_of_name(name, entries)
        if entry is not None:
            return entry["id"]
    return ""


def variant_options(entry) -> list:
    """Variant combo options of a language: [] when it declares none (the
    combo is hidden), else the generic variant and the declared ones."""
    if not entry or not entry.get("variants"):
        return []
    return [{"id": "", "name_key": GENERIC_VARIANT_KEY}] + list(entry["variants"])


def valid_variant(entry, variant_id) -> bool:
    """True if variant_id is the generic variant or declared by the language."""
    if not variant_id:
        return True
    return any(v["id"] == variant_id for v in (entry or {}).get("variants") or [])


def detect_variant(entry, text) -> str:
    """Variant detected on the text within the language (markers of the
    language module, first 256 KB); "" when none or no language."""
    if not entry or not entry.get("variants"):
        return ""
    return _languages.detect_variant(entry["id"], text or "")


def variant_after_detection(touched, current, detected) -> dict:
    """Variant combo state after a detection run: {variant, auto, glow}.

    Once the user touched the combo, detection no longer changes it (auto
    false). Otherwise the detected variant is taken; `auto` says it was
    detected (non-generic) and `glow` asks for the AI glow when the
    detection just set a new non-generic variant."""
    if touched:
        return {"variant": current, "auto": False, "glow": False}
    return {"variant": detected, "auto": bool(detected),
            "glow": bool(detected) and detected != current}


def auto_tag(fragment) -> bool:
    """True when the "auto" tag shows: a non-generic variant that was
    detected, not chosen by the user (`variant_auto`)."""
    return bool(fragment.get("variant")) and bool(fragment.get("variant_auto"))


def rename_for_language(name, entry) -> str:
    """File name after choosing a language: an extension of another
    language (or an unknown one) is replaced by the language's main
    extension; a name without one is left alone (saving adds it)."""
    name = str(name or "")
    if not entry or not entry["extensions"]:
        return name
    ext = extension_of(name)
    if not ext or ext in entry["extensions"]:
        return name
    return name[:len(name) - len(ext)] + entry["extensions"][0]


def is_large_text(text) -> bool:
    """True above LARGE_LINES lines or LARGE_BYTES bytes (UTF-8)."""
    text = text or ""
    if len(text) > LARGE_BYTES or count_lines(text) > LARGE_LINES:
        return True
    return len(text.encode("utf-8")) > LARGE_BYTES


def name_msg(name_key) -> Msg:
    """Display name of a language or variant (its i18n key)."""
    return Msg(name_key, {})


def unit_msg(entry, variant_id="") -> Msg:
    """"XML" for the generic variant, "XML (Android)" for a variant
    (language.withVariant)."""
    language = name_msg(entry["name_key"])
    for variant in entry.get("variants") or []:
        if variant_id and variant["id"] == variant_id:
            return Msg(WITH_VARIANT_KEY, {"language": language,
                                          "variant": name_msg(variant["name_key"])})
    return language


def pill_label(fragment, entries) -> Msg:
    """Text of a snippet chip: "name - Language" or "name - Language -
    Variant" (attachment.pill / attachment.pillVariant; the variant only
    when non-generic). The name is the display name (with the folder label
    of a repeated file name). Every pending snippet has a supported
    extension."""
    name = display_name(fragment.get("filename"), fragment.get("label"))
    entry = language_of_name(fragment.get("filename"), entries)
    if entry is None:
        return msg("attachment.pill", name=name, language="")
    variant_id = fragment.get("variant") or ""
    for variant in entry["variants"]:
        if variant_id and variant["id"] == variant_id:
            return msg("attachment.pillVariant", name=name,
                       language=name_msg(entry["name_key"]), variant=name_msg(variant["name_key"]))
    return msg("attachment.pill", name=name, language=name_msg(entry["name_key"]))
