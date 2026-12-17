"""Per-language definitions.

Each supported language is an instance of Language holding everything
that used to be hardcoded for Kotlin: file extensions, its own lexer,
symbol classification, path statements (package/import), the base
allowlist lists (data/base/<data_dir>/) and the comment and
interpolation syntax. There is no generic parser: every language ships
its own lexer.

The language is chosen PER BLOCK from the extension of the file name.
There is no default language: a name without an extension or with an
unknown extension has no language and the block is rejected, never
obfuscated blindly.

A language may declare variants (Variant): specializations that only
change which names are kept and which header lines are sent, never the
lexer or the obfuscation rules. A block is handled by its unit, the pair
(language, variant); "" is the generic variant.

Each language lives in its own subpackage (kotlin/, swift/, xml/, ...)
whose __init__ defines LANGUAGE; its helper modules (lexer, symbols,
rules) sit next to it. Code shared by several languages stays at this
level (clean_parse.py).

Languages are discovered: every direct submodule or subpackage of this
package that exposes a module-level LANGUAGE is registered (helper
modules have none). Adding a language never requires editing this file.
"""

from __future__ import annotations

import importlib
import pkgutil
import re
import threading
from dataclasses import dataclass
from typing import Callable

# Variant value that asks for detection (input only, never stored).
AUTO_VARIANT = "auto"
# Detection only looks at the start of the text: root attributes come
# first and a cost bound is needed for multi-MB files.
DETECT_LIMIT = 256 * 1024


@dataclass(frozen=True)
class Variant:
    """A specialization of a language: extra kept names and header lines.

    The lists are added to the lists of the language (which are the
    generic variant). Display name: the i18n key variant.<language>.<id>.
    """

    # Never "" (that is the generic variant).
    id: str
    # (category, file) relative to data/base/<language data_dir>/.
    lists: tuple = ()
    # Optional extra package prefixes file, same folder rule.
    package_prefixes: str = None
    # i18n keys of extra header lines.
    prompt_extra_keys: tuple = ()
    # Regex sources; any match on the content selects the variant.
    markers: tuple = ()


@dataclass(frozen=True)
class Language:
    """Everything specific to one programming language."""

    id: str
    # Extensions with a dot, lowercase; the first one is the main one.
    extensions: tuple
    # Fenced-block tags (```swift) that indicate this language.
    fence_tags: tuple
    # Lossless lexer and symbol classification.
    tokenize: Callable
    scan_symbols: Callable
    # Subfolder of data/base and lists (category, file) in order.
    data_dir: str
    lists: tuple
    # File with the allowed package prefixes (None if not applicable).
    package_prefixes: str
    # Keywords that open a path statement at the start of a line.
    path_statements: tuple
    # First path segments that are left unobfuscated.
    first_segments: frozenset
    # True: an import whose first segment is in the allowlist stays as is.
    import_by_allowlist: bool
    # Keywords that may sit between import and the path (import struct X.Y).
    import_kinds: frozenset
    # Line and block comment syntax (for the //@ai marker).
    line_comment: str
    block_comment: tuple
    # Interpolation inside a string body (counted in the report).
    interpolation: "re.Pattern"
    # True: the Android rules apply (R.<type>.<name> and the view access
    # plugins in Kotlin; resources in XML).
    android: bool = False
    # Optional hooks for a language that does not follow the generic
    # per-token traversal (XML). None: the Kotlin and Swift behavior.
    # obfuscate_block(tokens, ctx) -> text; obfuscate_name(name, tokens,
    # ctx) -> name; restore_block(text, mapping) -> RestoreResult;
    # leak_names(tokens, allowlist) -> [name]; resources(tokens,
    # name) -> [(type, name)] for the pre-send scan.
    obfuscate_block: Callable = None
    obfuscate_name: Callable = None
    restore_block: Callable = None
    leak_names: Callable = None
    resources: Callable = None
    # Optional: mask_kept(code, allowlist) -> code with the parts the
    # language keeps on purpose (not user names) blanked out, for the leak
    # scan of names (XML namespace prefixes and kept class paths).
    mask_kept: Callable = None
    # Optional: parses_cleanly(text) -> bool (no unterminated string or
    # comment, balanced brackets or tags). None counts as clean.
    parses_cleanly: Callable = None
    # Header data: an example of a new name with this language's shape
    # (NEW_Cls.kt), an example alias file name (Cls1.kt) and i18n keys of
    # extra header lines.
    prompt_new_example: str = ""
    prompt_file_example: str = ""
    prompt_extra_keys: tuple = ()
    # Optional: prompt_extra_when(mapping) -> bool. When set, the
    # prompt_extra_keys are sent only if it returns True for the chat
    # mapping (None when there is no mapping yet). None: always sent.
    prompt_extra_when: Callable = None
    # Declared variants (Variant), besides the generic one.
    variants: tuple = ()
    # True: snippets in this language feed the name autocomplete of the
    # message box (ui_logic.autocomplete), through tokenize and
    # scan_symbols. False for markup, whose names are not code names.
    suggests_names: bool = True

    @property
    def name_key(self) -> str:
        """i18n key of the display name."""
        return "language." + self.id

    def variant(self, identifier: str):
        """Declared variant by id, or None (also for the generic "")."""
        for variant in self.variants:
            if variant.id == identifier:
                return variant
        return None


_REGISTRY = {}


def register(language: Language) -> None:
    """Add a language to the registry (discovery calls it in module name
    order; the order is not significant)."""
    _REGISTRY[language.id] = language


def all_languages() -> list:
    """Registered languages in stable order."""
    return list(_registry().values())


def by_id(identifier: str):
    """Language by id, or None."""
    return _registry().get((identifier or "").strip().lower())


def extension(name: str) -> str:
    """Lowercase extension with a dot, or "" if there is none."""
    name = (name or "").strip()
    index = name.rfind(".")
    if index <= 0:
        return ""
    return name[index:].lower()


def split_filename(name: str):
    """(stem, extension) of a file name, the extension with its dot and
    its original case; "" when there is none (no default extension)."""
    index = name.rfind(".")
    if index <= 0:
        return name, ""
    return name[:index], name[index:]


def by_filename(name: str):
    """Language of a file name, or None.

    None when the name has no extension or its extension belongs to no
    supported language: there is no default language.
    """
    ext = extension(name)
    if not ext:
        return None
    for language in _registry().values():
        if ext in language.extensions:
            return language
    return None


def for_file(name: str) -> Language:
    """Language of an already accepted file name.

    Only for reading code that was accepted before (restore): its name
    always has a supported extension, so anything else fails loudly
    (ValueError). To accept a new block use by_filename and reject None.
    """
    language = by_filename(name)
    if language is None:
        raise ValueError(unsupported_message(name))
    return language


def unit_key(language_id: str, variant_id: str = "") -> str:
    """Key of a unit: the language id for the generic variant,
    language/variant otherwise."""
    return language_id + "/" + variant_id if variant_id else language_id


def parse_unit(key: str):
    """(language_id, variant_id) of a unit key."""
    language_id, _, variant_id = (key or "").partition("/")
    return language_id, variant_id


def sorted_units(keys) -> list:
    """Unit keys without repeats, sorted by (language id, variant id)."""
    return sorted(set(keys), key=parse_unit)


def is_variant(language: Language, variant_id) -> bool:
    """True if variant_id is acceptable input for the language: "" (the
    generic variant), "auto" (detect) or a variant it declares."""
    if variant_id in (None, "", AUTO_VARIANT):
        return True
    return language.variant(variant_id) is not None


_MARKERS = {}


def _markers(language: Language) -> tuple:
    """((variant id, [compiled markers]), ...) compiled once per language."""
    compiled = _MARKERS.get(language.id)
    if compiled is None:
        compiled = tuple(
            (variant.id, [re.compile(source) for source in variant.markers])
            for variant in language.variants
        )
        _MARKERS[language.id] = compiled
    return compiled


def detect_variant(language_id: str, text: str, name: str = "") -> str:
    """Variant of a text within the language already fixed by the extension.

    Searches the first DETECT_LIMIT characters for each variant's markers.
    Exactly one variant matches -> its id; none or several -> "" (the
    generic variant: no variant is assumed without a safe marker). Never
    picks a language. name is accepted for future use and ignored.
    """
    language = by_id(language_id)
    if language is None or not language.variants:
        return ""
    head = (text or "")[:DETECT_LIMIT]
    found = [
        variant_id for variant_id, patterns in _markers(language)
        if any(pattern.search(head) for pattern in patterns)
    ]
    return found[0] if len(found) == 1 else ""


def resolve_variant(language: Language, variant_id, text: str) -> str:
    """Stored variant of a block: "auto" (or None) is detected on the text;
    "" and declared ids stay. Call is_variant first to reject others."""
    if variant_id is None or variant_id == AUTO_VARIANT:
        return detect_variant(language.id, text)
    return variant_id


def unsupported_variant_message(name: str, variant_id: str) -> str:
    """Clear error for a variant its language does not declare (without the name)."""
    language = by_filename(name)
    declared = [variant.id for variant in language.variants] if language else []
    return "unknown variant: %s (declared: %s)" % (
        variant_id, ", ".join(declared) or "none",
    )


def by_fence_tag(tag: str):
    """Language of a fenced block tag (```swift), or None."""
    tag = (tag or "").strip().lower()
    if not tag:
        return None
    for language in _registry().values():
        if tag in language.fence_tags:
            return language
    return None


def supported_extensions() -> list:
    """All supported extensions, in registry order."""
    return [ext for language in _registry().values() for ext in language.extensions]


def unsupported_message(name: str) -> str:
    """Clear error for a file with an unknown extension (without the name)."""
    return "unsupported extension: %s (supported: %s)" % (
        extension(name) or "(none)",
        ", ".join(supported_extensions()),
    )


def string_body(literal: str) -> str:
    """Body of a STRING without delimiters: single or triple quotes and
    the hash marks of a Swift raw string."""
    hashes = len(literal) - len(literal.lstrip("#"))
    if hashes and literal.endswith("#" * hashes) and len(literal) >= 2 * hashes + 2:
        literal = literal[hashes:-hashes]
    if literal.startswith('"""') and literal.endswith('"""') and len(literal) >= 6:
        return literal[3:-3]
    if literal.startswith('"') and literal.endswith('"') and len(literal) >= 2:
        return literal[1:-1]
    return literal


def variant_name_key(language: Language, variant: Variant) -> str:
    """i18n key of a variant's display name: variant.<language>.<id>."""
    return "variant.%s.%s" % (language.id, variant.id)


def tag_id(language: Language) -> str:
    """Fence tag the AI is asked to use for the language (the first one)."""
    return language.fence_tags[0] if language.fence_tags else language.id


def for_config() -> list:
    """List for the configuration view (contract.LanguageView): [{id,
    extensions, name_key, tag, variants: [{id, name_key}]}]."""
    return [
        {
            "id": language.id,
            "extensions": list(language.extensions),
            "name_key": language.name_key,
            "tag": tag_id(language),
            "variants": [
                {"id": variant.id, "name_key": variant_name_key(language, variant)}
                for variant in language.variants
            ],
        }
        for language in _registry().values()
    ]


_LOCK = threading.RLock()
_LOADED = False
_LOADING = False


def _load() -> None:
    """Register every direct submodule or subpackage that exposes LANGUAGE.

    They are imported in name order; shared helper modules have no
    LANGUAGE and are skipped (a language's own helpers live inside its
    subpackage and are not walked here). Registration order is not
    significant anywhere.
    """
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda item: item.name):
        module = importlib.import_module("%s.%s" % (__name__, info.name))
        language = getattr(module, "LANGUAGE", None)
        if isinstance(language, Language):
            register(language)


def _registry() -> dict:
    """The registry, discovered on first use.

    Discovery is lazy because helper modules import the core (which
    imports this package): running it when this package is imported
    would create import cycles.
    """
    global _LOADED, _LOADING
    if not _LOADED:
        with _LOCK:
            # A module imported by the discovery itself sees the partial
            # registry instead of starting it again.
            if not _LOADED and not _LOADING:
                _LOADING = True
                try:
                    _load()
                    _LOADED = True
                finally:
                    _LOADING = False
    return _REGISTRY
