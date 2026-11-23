"""Definicion de Java: reutiliza el lexer y el clasificador de Kotlin.

Comentarios, strings, chars y text blocks (\"\"\") se tokenizan igual; los
simbolos se clasifican con las mismas heuristicas (el kind solo decide el
prefijo del alias). Las listas de la libreria estandar y de Android se
comparten con Kotlin (data/base/kotlin) y solo las keywords son propias.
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
    # Java no interpola; "$" es parte de los identificadores.
    interpolacion=re.compile(r"(?!)"),
    android=True,
)
