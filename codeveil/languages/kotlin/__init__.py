"""Kotlin definition: the first instance of the per-language format.

The lexer (codeveil/core/lexer.py) and the classification
(codeveil/core/symbols.py) are the original ones; here only the data that
used to be hardcoded in the code and in data/base is declared.
"""

from __future__ import annotations

import re

from ...android.resources import in_mapping as _android_resources_used
from ...core.lexer import tokenize
from ...core.symbols import scan_symbols
from ...libraries import LibraryPacks
from .. import Language
from ..clean_parse import parses_cleanly as _clean


def _parses_cleanly(text: str) -> bool:
    return _clean(tokenize(text))


KOTLIN = Language(
    id="kotlin",
    extensions=(".kt", ".kts"),
    fence_tags=("kotlin", "kt", "kts"),
    tokenize=tokenize,
    scan_symbols=scan_symbols,
    data_dir="kotlin",
    lists=(
        ("keywords", "keywords.txt"),
        ("kotlin", "kotlin.txt"),
        ("kotlin", "kotlin_members.txt"),
        ("kotlin", "stdlib.txt"),
        ("kotlin", "stdlib_members.txt"),
        ("java", "java.txt"),
        ("java", "java_members.txt"),
        ("android", "android.txt"),
        ("android", "android_members.txt"),
        ("libs", LibraryPacks("jvm")),
        ("gradle", "../groovy/gradle.txt"),
    ),
    package_prefixes="package_prefixes.txt",
    path_statements=("package", "import"),
    first_segments=frozenset(("com", "org", "io", "net", "mx", "dev", "app")),
    import_by_allowlist=False,
    import_kinds=frozenset(),
    line_comment="//",
    block_comment=("/*", "*/"),
    # $ followed by a letter or a brace.
    interpolation=re.compile(r"\$[A-Za-z{]"),
    # R.<type>.<name> and view access.
    android=True,
    parses_cleanly=_parses_cleanly,
    prompt_new_example="NEW_Cls.kt",
    prompt_file_example="Cls1.kt",
    prompt_extra_keys=("prompt.extra.androidResources",),
    # Only when the obfuscation produced Android resource aliases.
    prompt_extra_when=_android_resources_used,
)

LANGUAGE = KOTLIN
