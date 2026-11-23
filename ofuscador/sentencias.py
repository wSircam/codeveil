"""Sentencias de ruta: package e import (04 D.5), por lenguaje.

Movido desde obfuscate.py en la etapa 9. Las keywords que abren una
sentencia (package/import en Kotlin, import en Swift), el primer
segmento que se deja y si un import se conserva por la allowlist salen
de la definicion del lenguaje (ofuscador/lenguajes).
"""

from __future__ import annotations

from .lexer import TOKEN_IDENT, TOKEN_PUNCT, TOKEN_WS
from .textproc import _shape_kind

ROUTE_WORDS = ("package", "import", "as")


def kind_of(symbols: dict, name: str) -> str:
    """Kind de un nombre segun el escaneo previo, o por forma."""
    entry = symbols.get(name)
    if entry is not None:
        return entry[1]
    return _shape_kind(name)


def at_statement_start(tokens: list, index: int) -> bool:
    """True si el token es el primero de su linea (04 D.5)."""
    if index == 0:
        return True
    previous = tokens[index - 1]
    return previous.type == TOKEN_WS and "\n" in previous.text


def statement_end(tokens: list, start: int) -> int:
    """Indice exclusivo del fin de la sentencia: fin de linea o ;."""
    index = start + 1
    total = len(tokens)
    while index < total:
        token = tokens[index]
        if token.type == TOKEN_PUNCT and token.text == ";":
            return index + 1
        if "\n" in token.text:
            return index
        index += 1
    return total


def is_statement(tokens: list, index: int, lenguaje) -> bool:
    """True si tokens[index] abre una sentencia de ruta del lenguaje."""
    token = tokens[index]
    return (
        token.type == TOKEN_IDENT
        and token.text in lenguaje.sentencias_ruta
        and at_statement_start(tokens, index)
    )


def _kind_index(tokens, start, end, lenguaje):
    """Indice del tipo de un import Swift (import struct X.Y), o None."""
    if not lenguaje.import_tipos:
        return None
    for index in range(start + 1, end):
        token = tokens[index]
        if token.type == TOKEN_WS:
            continue
        if token.type == TOKEN_IDENT and token.text in lenguaje.import_tipos:
            return index
        return None
    return None


def _ident(name, mapping, allowlist, symbols) -> str:
    """IDENT normal dentro de la sentencia: allowlist o alias."""
    if allowlist.keeps(name):
        return name
    return mapping.ensure_symbol(name, kind_of(symbols, name))


def route_parts(tokens, start, end, lenguaje):
    """Partes de una sentencia package o import.

    Devuelve (kind_index, as_index, route_end, segment_indexes, dotted):
    el indice del tipo Swift (o None), el de `as` (o None), el fin exclusivo
    de la ruta, los indices de sus segmentos y la ruta con puntos.
    """
    kind_index = _kind_index(tokens, start, end, lenguaje)
    as_index = None
    for index in range(start + 1, end):
        token = tokens[index]
        if token.type == TOKEN_IDENT and token.text == "as":
            as_index = index
            break
    route_end = as_index if as_index is not None else end
    segment_indexes = [
        index
        for index in range(start + 1, route_end)
        if tokens[index].type == TOKEN_IDENT and index != kind_index
    ]
    dotted = ".".join(tokens[index].text for index in segment_indexes)
    return kind_index, as_index, route_end, segment_indexes, dotted


def keeps_verbatim(dotted, segment_indexes, tokens, allowlist, lenguaje) -> bool:
    """True si la sentencia se conserva entera por la allowlist (prefijo de
    paquete o, en Swift, modulo permitido)."""
    if allowlist.keeps_package(dotted):
        return True
    return bool(
        lenguaje.import_por_allowlist
        and segment_indexes
        and allowlist.keeps(tokens[segment_indexes[0]].text)
    )


def render_pkg_import(tokens, start, end, mapping, allowlist, symbols, lenguaje,
                      ident_hook=None) -> str:
    """Renderiza una sentencia package o import (04 D.5).

    ident_hook(tokens, indice) (opcional, Android) puede dar el texto del
    ultimo segmento de un import (ActivityCarritoBinding) o None.
    """
    is_import = tokens[start].text == "import"
    kind_index, as_index, route_end, segment_indexes, dotted = route_parts(
        tokens, start, end, lenguaje
    )
    verbatim = "".join(token.text for token in tokens[start:end])
    if keeps_verbatim(dotted, segment_indexes, tokens, allowlist, lenguaje):
        return verbatim
    # Solo en un import el ultimo segmento se trata como IDENT normal
    # (para que coincida con el alias de la clase), salvo que la ruta
    # termine en ".*" o en un punto colgando.
    last_index = None
    if segment_indexes and is_import and as_index is None:
        last_candidate = segment_indexes[-1]
        trailing = [
            token
            for token in tokens[last_candidate + 1 : route_end]
            if token.type != TOKEN_WS
        ]
        if not trailing:
            last_index = last_candidate
    out = []
    for index in range(start, end):
        token = tokens[index]
        is_segment = (
            index < route_end
            and token.type == TOKEN_IDENT
            and token.text not in ROUTE_WORDS
            and index != kind_index
        )
        if not is_segment:
            if token.type == TOKEN_IDENT and index >= route_end:
                # Alias local de un import: IDENT normal.
                out.append(_ident(token.text, mapping, allowlist, symbols))
            else:
                out.append(token.text)
            continue
        name = token.text
        if segment_indexes and index == segment_indexes[0]:
            if name in lenguaje.primeros_segmentos:
                out.append(name)
            else:
                out.append(mapping.ensure_symbol(name, "pkg"))
        elif last_index is not None and index == last_index:
            hooked = ident_hook(tokens, index) if ident_hook is not None else None
            out.append(hooked if hooked is not None else _ident(name, mapping, allowlist, symbols))
        else:
            out.append(mapping.ensure_symbol(name, "pkg"))
    return "".join(out)


def imported_kept_names(all_tokens, langs, allowlist) -> list:
    """Nombres importados por un import que se conserva entero (prefijo de
    paquete de la allowlist, p.ej. java.util.concurrent.atomic.AtomicBoolean).

    El import se deja igual, asi que el nombre tambien debe quedar igual en
    el cuerpo (sin esto el import decia AtomicBoolean y el uso Cls3).
    Solo el ultimo segmento de un `import` simple (sin `as` ni `.*`).
    """
    names = []
    for tokens, lenguaje in zip(all_tokens, langs):
        for index in range(len(tokens)):
            if tokens[index].text != "import" or not is_statement(tokens, index, lenguaje):
                continue
            end = statement_end(tokens, index)
            _kind, as_index, route_end, segments, dotted = route_parts(
                tokens, index, end, lenguaje
            )
            if as_index is not None or not segments:
                continue
            rest = tokens[segments[-1] + 1 : route_end]
            if any(t.type != TOKEN_WS and t.text != ";" for t in rest):
                continue
            if not allowlist.keeps_package(dotted):
                continue
            name = tokens[segments[-1]].text
            if name not in names:
                names.append(name)
    return names
