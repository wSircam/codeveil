"""Java language definition: reuses Kotlin's lexer and symbol classifier.

Comments, strings, chars and text blocks (\"\"\") tokenize the same way;
symbols are classified with the same heuristics (the kind only decides
the alias prefix). Standard-library and Android lists are shared with
Kotlin (data/base/kotlin); the keywords and the JDK lists (jdk.txt: java.lang
types used without an import, standard exceptions; jdk_members.txt:
Double.parseDouble, String.format, ...) are Java's own.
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


JAVA = Language(
    id="java",
    extensions=(".java",),
    fence_tags=("java",),
    tokenize=tokenize,
    scan_symbols=scan_symbols,
    data_dir="java",
    lists=(
        ("keywords", "keywords.txt"),
        ("java", "../kotlin/java.txt"),
        ("java", "../kotlin/java_members.txt"),
        ("java", "jdk.txt"),
        ("java", "jdk_members.txt"),
        ("android", "../kotlin/android.txt"),
        ("android", "../kotlin/android_members.txt"),
        ("libs", LibraryPacks("jvm")),
    ),
    package_prefixes="../kotlin/package_prefixes.txt",
    path_statements=("package", "import"),
    first_segments=frozenset(("com", "org", "io", "net", "mx", "dev", "app")),
    import_by_allowlist=False,
    import_kinds=frozenset(("static",)),
    line_comment="//",
    block_comment=("/*", "*/"),
    # Java has no interpolation; "$" is part of identifiers.
    interpolation=re.compile(r"(?!)"),
    android=True,
    parses_cleanly=_parses_cleanly,
    prompt_new_example="NEW_Cls.java",
    prompt_file_example="Cls1.java",
    prompt_extra_keys=("prompt.extra.androidResources",),
    # Only when the obfuscation produced Android resource aliases.
    prompt_extra_when=_android_resources_used,
)

LANGUAGE = JAVA
