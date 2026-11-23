"""Definicion de Swift (etapa 9): primer lenguaje adicional a Kotlin.

Lexer en swift_lexer.py y clasificacion en swift_symbols.py. Swift no
tiene package: solo `import Modulo` (o `import struct Modulo.Tipo`). Un
import cuyo modulo esta en la allowlist (UIKit, Foundation, SwiftUI,
Combine...) queda igual; si no, el modulo se ofusca como pkgN.
"""

from __future__ import annotations

import re

from . import Lenguaje
from .swift_lexer import tokenize
from .swift_symbols import IMPORT_KINDS, scan_symbols

SWIFT = Lenguaje(
    id="swift",
    extensiones=(".swift",),
    etiquetas=("swift",),
    tokenize=tokenize,
    scan_symbols=scan_symbols,
    datos="swift",
    listas=(
        ("keywords", "keywords.txt"),
        ("swift", "swift.txt"),
        ("apple", "apple_tipos.txt"),
        ("apple", "apple_miembros.txt"),
    ),
    prefijos_paquete=None,
    sentencias_ruta=("import",),
    primeros_segmentos=frozenset(),
    import_por_allowlist=True,
    import_tipos=IMPORT_KINDS,
    comentario_linea="//",
    comentario_bloque=("/*", "*/"),
    # \( o \#( (raw string) abre una interpolacion.
    interpolacion=re.compile(r"\\#*\("),
)
