"""Java language definition: reuses Kotlin's lexer and symbol classifier.

Comments, strings, chars and text blocks (\"\"\") tokenize the same way;
symbols are classified with the same heuristics (the kind only decides
the alias prefix). Standard-library and Android lists are shared with
Kotlin (data/base/kotlin); only the keywords are Java's own.
"""

from __future__ import annotations

import re

from ..lexer import tokenize
from ..symbols import scan_symbols
from . import Language

JAVA = Language(
    id="java",
    extensiones=(".java",),
    etiquetas=("java",),
    tokenize=tokenize,
    scan_symbols=scan_symbols,
    datos="java",
    listas=(
        ("keywords", "keywords.txt"),
        ("java", "../kotlin/java.txt"),
        ("java", "../kotlin/java_miembros.txt"),
        ("android", "../kotlin/android.txt"),
        ("android", "../kotlin/android_miembros.txt"),
        ("libs", "../kotlin/libs.txt"),
    ),
    prefijos_paquete="../kotlin/prefijos_paquete.txt",
    sentencias_ruta=("package", "import"),
    primeros_segmentos=frozenset(("com", "org", "io", "net", "mx", "dev", "app")),
    import_por_allowlist=False,
    import_tipos=frozenset(("static",)),
    comentario_linea="//",
    comentario_bloque=("/*", "*/"),
    # Java has no interpolation; "$" is part of identifiers.
    interpolacion=re.compile(r"(?!)"),
    android=True,
)
