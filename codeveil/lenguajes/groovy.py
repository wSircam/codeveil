"""Definicion de Groovy (scripts de Gradle: .gradle).

El lexer es el de Kotlin con un anadido: los strings de comillas simples
('...' y '''...''') son strings en Groovy, no chars; sin esto su contenido
(por ejemplo 'com.libreria:nombre:1.0') se tokenizaria y se ofuscaria.
Sin soporte: slashy strings (/.../) y dollar-slashy, ambiguos con la
division.
"""

from __future__ import annotations

import re

from .. import lexer as _kotlin
from ..symbols import scan_symbols
from . import Language


def _skip_single(source: str, start: int) -> int:
    """Fin de un string '...' (no cruza linea) o '''...''' (si)."""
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
    """Tokeniza sin perdida; sin lanzar excepciones."""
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
    extensiones=(".gradle", ".groovy"),
    etiquetas=("groovy", "gradle"),
    tokenize=tokenize,
    scan_symbols=scan_symbols,
    datos="groovy",
    listas=(
        ("keywords", "keywords.txt"),
        ("gradle", "gradle.txt"),
        ("gradle", "gradle_comunes.txt"),
        ("java", "../kotlin/java.txt"),
        ("java", "../kotlin/java_miembros.txt"),
        ("android", "../kotlin/android.txt"),
        ("libs", "../kotlin/libs.txt"),
    ),
    prefijos_paquete="../kotlin/prefijos_paquete.txt",
    sentencias_ruta=("package", "import"),
    primeros_segmentos=frozenset(("com", "org", "io", "net", "mx", "dev", "app")),
    import_por_allowlist=False,
    import_tipos=frozenset(("static",)),
    comentario_linea="//",
    comentario_bloque=("/*", "*/"),
    interpolacion=re.compile(r"\$[A-Za-z{]"),
)
