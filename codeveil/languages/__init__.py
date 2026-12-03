"""Per-language definitions.

Each supported language is an instance of Language holding everything
that used to be hardcoded for Kotlin: file extensions, its own lexer,
symbol classification, path statements (package/import), the base
allowlist lists (data/base/<data_dir>/) and the comment and
interpolation syntax. There is no generic parser: every language ships
its own lexer.

The language is chosen PER BLOCK from the extension of the file name. A
name without an extension is Kotlin. An unknown extension has no
language: the block is rejected, never obfuscated blindly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

DEFAULT = "kotlin"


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


_REGISTRY = {}


def register(language: Language) -> None:
    """Add a language to the registry (stable registration order)."""
    _REGISTRY[language.id] = language


def all_languages() -> list:
    """Registered languages in stable order."""
    return list(_REGISTRY.values())


def by_id(identifier: str):
    """Language by id, or None."""
    return _REGISTRY.get((identifier or "").strip().lower())


def default() -> Language:
    """The default language (Kotlin)."""
    return _REGISTRY[DEFAULT]


def extension(name: str) -> str:
    """Lowercase extension with a dot, or "" if there is none."""
    name = (name or "").strip()
    index = name.rfind(".")
    if index <= 0:
        return ""
    return name[index:].lower()


def by_filename(name: str):
    """Language of a file name; without an extension it is Kotlin.

    Returns None if the extension belongs to no supported language.
    """
    ext = extension(name)
    if not ext:
        return default()
    for language in _REGISTRY.values():
        if ext in language.extensions:
            return language
    return None


def for_file(name: str) -> Language:
    """Language of a file name; Kotlin if it is not recognized.

    Only for reading already accepted code (restore); to accept a new
    block use by_filename and reject the None.
    """
    return by_filename(name) or default()


def ids_for_files(names) -> list:
    """Language ids of the given names, without repeats, in order."""
    ids = []
    for name in names:
        language = by_filename(name)
        if language is not None and language.id not in ids:
            ids.append(language.id)
    return ids


def by_fence_tag(tag: str):
    """Language of a fenced block tag (```swift), or None."""
    tag = (tag or "").strip().lower()
    if not tag:
        return None
    for language in _REGISTRY.values():
        if tag in language.fence_tags:
            return language
    return None


def supported_extensions() -> list:
    """All supported extensions, in registration order."""
    return [ext for language in _REGISTRY.values() for ext in language.extensions]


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


def for_config() -> list:
    """List for the configuration view: [{id, extensions}]."""
    return [
        {"id": language.id, "extensions": list(language.extensions)}
        for language in _REGISTRY.values()
    ]


def _load() -> None:
    """Register the bundled languages (Kotlin first)."""
    from . import groovy, java, kotlin, swift, xml

    register(kotlin.KOTLIN)
    register(java.JAVA)
    register(groovy.GROOVY)
    register(swift.SWIFT)
    register(xml.XML)


_load()
