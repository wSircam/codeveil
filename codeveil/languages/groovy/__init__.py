"""Groovy language definition (Gradle scripts: .gradle).

The lexer is Kotlin's plus one addition: single-quoted strings ('...'
and '''...''') are strings in Groovy, not chars; without this their
content (e.g. 'com.library:name:1.0') would be tokenized and obfuscated.
Unsupported: slashy strings (/.../) and dollar-slashy, ambiguous with
division.
"""

from __future__ import annotations

import re

from ...core import lexer as _kotlin
from ...core.symbols import scan_symbols
from ...libraries import LibraryPacks
from .. import Language
from ..clean_parse import parses_cleanly as _clean


def _skip_single(source: str, start: int) -> int:
    """End of a '...' string (single line) or '''...''' (multi-line)."""
    length = len(source)
    if source.startswith("'''", start):
        end = source.find("'''", start + 3)
        return length if end == -1 else end + 3
    position = start + 1
    while position < length:
        char = source[position]
        if char == "\\" and position + 1 < length and source[position + 1] != "\n":
            position += 2
        elif char == "'":
            return position + 1
        elif char == "\n":
            return position
        else:
            position += 1
    return length


def tokenize(source: str) -> list:
    """Lossless tokenizer; never raises."""
    tokens = []
    position = 0
    length = len(source)
    while position < length:
        if source[position] == "'":
            end = _skip_single(source, position)
            token = _kotlin.Token(_kotlin.TOKEN_STRING, source[position:end])
            position = end
        else:
            token, position = _kotlin._next_token(source, position)
        tokens.append(token)
    return tokens


GROOVY = Language(
    id="groovy",
    extensions=(".gradle", ".groovy"),
    fence_tags=("groovy", "gradle"),
    tokenize=tokenize,
    scan_symbols=scan_symbols,
    data_dir="groovy",
    lists=(
        ("keywords", "keywords.txt"),
        ("gradle", "gradle.txt"),
        ("gradle", "gradle_common.txt"),
        ("java", "../kotlin/java.txt"),
        ("java", "../kotlin/java_members.txt"),
        ("android", "../kotlin/android.txt"),
        ("libs", LibraryPacks("jvm")),
    ),
    package_prefixes="../kotlin/package_prefixes.txt",
    path_statements=("package", "import"),
    first_segments=frozenset(("com", "org", "io", "net", "mx", "dev", "app")),
    import_by_allowlist=False,
    import_kinds=frozenset(("static",)),
    line_comment="//",
    block_comment=("/*", "*/"),
    interpolation=re.compile(r"\$[A-Za-z{]"),
    parses_cleanly=lambda text: _clean(tokenize(text)),
    prompt_new_example="NEW_Cls.groovy",
    prompt_file_example="File1.gradle",
)

LANGUAGE = GROOVY
