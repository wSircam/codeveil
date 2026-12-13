"""Swift definition: the first language besides Kotlin.

Lexer in swift_lexer.py and classification in swift_symbols.py. Swift
has no package: only `import Module` (or `import struct Module.Type`).
An import whose module is in the allowlist (UIKit, Foundation, SwiftUI,
Combine...) stays as is; otherwise the module is obfuscated as pkgN.
Apple frameworks with generic names (Testing, SwiftData...) are library
packs of the "swift" ecosystem (data/libs): their names only count once
a chat imports the module.
"""

from __future__ import annotations

import re

from . import Language
from ..libraries import LibraryPacks
from .swift_lexer import tokenize
from .swift_symbols import IMPORT_KINDS, scan_symbols
from .clean_parse import parses_cleanly as _clean


def _parses_cleanly(text: str) -> bool:
    return _clean(tokenize(text))


SWIFT = Language(
    id="swift",
    extensions=(".swift",),
    fence_tags=("swift",),
    tokenize=tokenize,
    scan_symbols=scan_symbols,
    data_dir="swift",
    lists=(
        ("keywords", "keywords.txt"),
        ("swift", "swift.txt"),
        ("apple", "apple_types.txt"),
        ("apple", "apple_members.txt"),
        ("libs", LibraryPacks("swift")),
    ),
    package_prefixes=None,
    path_statements=("import",),
    first_segments=frozenset(),
    import_by_allowlist=True,
    import_kinds=IMPORT_KINDS,
    line_comment="//",
    block_comment=("/*", "*/"),
    # \( or \#( (raw string) opens an interpolation.
    interpolation=re.compile(r"\\#*\("),
    parses_cleanly=_parses_cleanly,
    prompt_new_example="NEW_Cls.swift",
    prompt_file_example="Cls1.swift",
)

LANGUAGE = SWIFT
