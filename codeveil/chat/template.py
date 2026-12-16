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
# with the same gaps as the template (filled in from the units of the chat).
SYSTEM_API_FALLBACK = (
    "You are a programming assistant that works with obfuscated code."
    " {{LANGUAGES}} Names are aliases (Cls1, fn1, prop1, CONST_1, STR_1,"
    " TERM_1): use them exactly as they are.\n{{EXTRA}}Every new name, id or"
    " resource starts with NEW_ (for example {{EXAMPLE}}). Answer in markdown"
    " and always tag every ``` code block with its language id{{TAGS}}, even"
    " short or partial code; if it is a file, write before it File:"
    " <alias name>, for example File: {{FILE_EXAMPLE}}."
)

# English texts of the header fills, used when an i18n key is missing.
FILL_FALLBACKS = {
    "prompt.languagesSome": "The code in this chat is {list}.",
    "prompt.languagesNone": "This chat has no code yet.",
    "prompt.listAnd": "{items} and {last}",
    "prompt.listOr": "{items} or {last}",
    "language.withVariant": "{language} ({variant})",
    "prompt.extra.networkMarkers": (
        "- URL_1, EMAIL_1, IP_1 and HOST_1 stand for URLs, emails, IP addresses"
        " and host names that are hidden from you. Keep them exactly as they"
        " are; never guess or invent the real values."
    ),
    "prompt.extra.androidResources": (
        "- Android resources appear as {list}. Use them exactly as they are."
    ),
    "prompt.extra.androidResourcesBinding": (
        "- Android resources appear as {list} (in View Binding they look like"
        " {binding}). Use them exactly as they are."
    ),
    "prompt.extra.sameNameFiles": (
        "- Some files share a name and are told apart by a number: Cls1.kt,"
        " Cls1.kt #2 and Cls1.kt #3 are different files. Keep the full name,"
        " number included, in File: lines and whenever you refer to them."
    ),
}

# Conditional header line sent when the chat has files with a " #n" marker
# (same file name, different folders). Generic: it names no chat alias.
SAME_NAME_KEY = "prompt.extra.sameNameFiles"
# Conditional header line sent when the chat map has network markers
# (URL_1, EMAIL_1, IP_1, HOST_1) that replaced values typed in the prose.
NETWORK_KEY = "prompt.extra.networkMarkers"

# Header line about Android resource aliases. It is built from what the
# chat mapping holds: only the resource types that were really aliased are
# named, and the View Binding forms only when code (not only XML) is sent.
ANDROID_RESOURCES_KEY = "prompt.extra.androidResources"
ANDROID_BINDING_KEY = "prompt.extra.androidResourcesBinding"
# View Binding form of the alias of a resource type (ids and layouts only).
BINDING_FORMS = (("id", "resIdN"), ("layout", "ResLayoutNBinding"))

# Example of a new name and of an alias file name that fit any language.
GENERIC_NEW_EXAMPLE = "NEW_Name"
GENERIC_FILE_EXAMPLE = "File1"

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
PLACEHOLDER = re.compile(r"\{\{[A-Z_]+\}\}")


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


def _catalog(language):
    from ..i18n import load_language

    return load_language(normalize_language(language))


def pr_review_request(language=None) -> str:
    """The review request a pull request review sends after the user's own
    words (in the UI language): what the base/head pieces are and which
    basic problems to point out."""
    return _catalog(language).t("prReview.request")


def _message(catalog, key: str, params=None, default=None):
    """Text of an i18n key with its {placeholders} filled; the English
    fallback (FILL_FALLBACKS, else `default`) when the key is missing."""
    from ..i18n.catalog import interpolate

    text = catalog.raw(key)
    if text is None:
        text = FILL_FALLBACKS.get(key, default)
    if text is None:
        return None
    return interpolate(text, params)


def join_list(catalog, items: list, key: str) -> str:
    """Items joined as "a, b and c" (key prompt.listAnd or prompt.listOr)."""
    items = [item for item in items if item]
    if len(items) <= 1:
        return items[0] if items else ""
    return _message(catalog, key, {"items": ", ".join(items[:-1]), "last": items[-1]})


def unit_name(catalog, language, variant_id: str = "") -> str:
    """Display name of a unit: "Kotlin", or "XML (Android)" for a variant
    (language.<id>, variant.<language>.<id>, language.withVariant)."""
    name = _message(catalog, language.name_key, default=language.id)
    if not variant_id:
        return name
    from ..languages import variant_name_key

    declared = language.variant(variant_id)
    key = variant_name_key(language, declared) if declared else "variant.%s.%s" % (language.id, variant_id)
    variant = _message(catalog, key, default=variant_id)
    return _message(catalog, "language.withVariant", {"language": name, "variant": variant})


def android_resources_line(catalog, mapping, with_code: bool):
    """Header line naming the resource alias shapes in the chat mapping
    (res_layout_N and res_string_N, in a fixed type order), plus their View
    Binding forms when with_code (a code unit, not only XML, declared the
    line); None when the mapping has no resource aliases."""
    from ..android import resources

    by_type = getattr(getattr(mapping, "resources", None), "by_type", None) or {}
    types = [res_type for res_type in resources.PRIORITY if by_type.get(res_type)]
    if not types:
        return None
    shapes = join_list(catalog, ["res_%s_N" % res_type for res_type in types], "prompt.listAnd")
    binding = [form for res_type, form in BINDING_FORMS if with_code and res_type in types]
    if binding:
        return _message(catalog, ANDROID_BINDING_KEY,
                        {"list": shapes, "binding": join_list(catalog, binding, "prompt.listAnd")})
    return _message(catalog, ANDROID_RESOURCES_KEY, {"list": shapes})


def header_fills(units=(), language=None, mapping=None, same_names=False) -> dict:
    """Values of the {{X}} gaps for the chat units (unit keys, see
    languages.unit_key) in the UI language. Everything specific to a
    language or variant comes from the language modules and the i18n
    files; unknown units are skipped. mapping (the chat mapping, or
    None) feeds the optional Language.prompt_extra_when conditions.
    same_names (the chat has a file alias with a " #n" marker) adds the
    generic line that tells the AI to keep the number, once, after the
    language lines; network markers in the mapping add the line that
    explains them."""
    from .. import languages

    catalog = _catalog(language)
    present = []
    for key in languages.sorted_units(units or ()):
        language_id, variant_id = languages.parse_unit(key)
        found = languages.by_id(language_id)
        if found is None:
            continue
        variant = found.variant(variant_id) if variant_id else None
        if variant_id and variant is None:
            variant_id = ""
        present.append((found, variant_id, variant))
    names = []
    tags = []
    news = [GENERIC_NEW_EXAMPLE]
    files = []
    extra_keys = []
    # Keys declared by a language itself (code), not only by a variant.
    language_keys = set()
    seen = set()
    for found, variant_id, variant in present:
        names.append(unit_name(catalog, found, variant_id))
        keys = list(variant.prompt_extra_keys if variant else ())
        if found.prompt_extra_when is None or found.prompt_extra_when(mapping):
            keys = list(found.prompt_extra_keys) + keys
            language_keys.update(found.prompt_extra_keys)
        for key in keys:
            if key not in extra_keys:
                extra_keys.append(key)
        if found.id in seen:
            continue
        seen.add(found.id)
        tags.append(languages.tag_id(found))
        if found.prompt_new_example:
            news.append(found.prompt_new_example)
        if found.prompt_file_example:
            files.append(found.prompt_file_example)
    if names:
        sentence = _message(catalog, "prompt.languagesSome",
                            {"list": join_list(catalog, names, "prompt.listAnd")})
    else:
        sentence = _message(catalog, "prompt.languagesNone")
    tags_text = (" (%s)" % join_list(catalog, tags, "prompt.listOr")) if tags else ""
    extra = ""
    if same_names:
        extra_keys.append(SAME_NAME_KEY)
    if mapping is not None and getattr(mapping, "network", None):
        extra_keys.append(NETWORK_KEY)
    for key in extra_keys:
        if key == ANDROID_RESOURCES_KEY:
            line = android_resources_line(catalog, mapping, key in language_keys)
        else:
            line = _message(catalog, key)
        if line:
            extra += line + "\n"
    return {
        "LANGUAGES": sentence,
        "TAGS": tags_text,
        "EXAMPLE": join_list(catalog, list(dict.fromkeys(news)), "prompt.listOr"),
        "FILE_EXAMPLE": join_list(catalog, files, "prompt.listOr") or GENERIC_FILE_EXAMPLE,
        "EXTRA": extra,
    }


def load_api_system(units=(), language=None, home=None, mapping=None,
                    same_names=False) -> str:
    """API mode system message (the i18n default of the language, or the
    override in config.json of `home`) with the gaps filled in from the
    chat units (unit keys such as "kotlin" or "xml/android"; none: the
    generic wording that names no language), the chat mapping (for
    conditional header lines, see Language.prompt_extra_when) and
    same_names (see header_fills)."""
    text = custom_system_text(home, language)
    if text is None:
        text = default_system_text(language)
    text = _fill(text.replace("\r\n", "\n"),
                 header_fills(units, language, mapping, same_names))
    return text.rstrip("\n")


def load_api_title() -> str:
    """Automatic title instruction (templates/title_api.md)."""
    text = _read_file("title_api.md")
    if text is None or not text.strip():
        text = TITLE_API_FALLBACK
    return text.replace("\r\n", "\n").strip()
