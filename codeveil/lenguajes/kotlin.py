"""Definicion de Kotlin: la primera instancia del formato por lenguaje.

El lexer (codeveil/lexer.py) y la clasificacion (codeveil/symbols.py)
son los de siempre; aqui solo se declaran los datos que antes estaban
fijos en el codigo y en data/base.
"""

from __future__ import annotations

import re

from ..lexer import tokenize
from ..symbols import scan_symbols
from . import Language

KOTLIN = Language(
    id="kotlin",
    extensiones=(".kt", ".kts"),
    etiquetas=("kotlin", "kt", "kts"),
    tokenize=tokenize,
    scan_symbols=scan_symbols,
    datos="kotlin",
    listas=(
        ("keywords", "keywords.txt"),
        ("kotlin", "kotlin.txt"),
        ("kotlin", "kotlin_miembros.txt"),
        ("kotlin", "stdlib.txt"),
        ("kotlin", "stdlib_miembros.txt"),
        ("java", "java.txt"),
        ("java", "java_miembros.txt"),
        ("android", "android.txt"),
        ("android", "android_miembros.txt"),
        ("libs", "libs.txt"),
        ("gradle", "../groovy/gradle.txt"),
    ),
    prefijos_paquete="prefijos_paquete.txt",
    sentencias_ruta=("package", "import"),
    primeros_segmentos=frozenset(("com", "org", "io", "net", "mx", "dev", "app")),
    import_por_allowlist=False,
    import_tipos=frozenset(),
    comentario_linea="//",
    comentario_bloque=("/*", "*/"),
    # $ seguido de letra o llave (04 D, regla de strings).
    interpolacion=re.compile(r"\$[A-Za-z{]"),
    # R.<tipo>.<nombre> y acceso a vistas (etapa 11, 04_I).
    android=True,
)
