"""Restauracion de un bloque XML (etapa 11, 04_I).

Token por token con el lexer de XML:
- STRING o TEXT que es exactamente STR_n -> el texto original (sin las
  comillas del literal; un valor de atributo conserva sus comillas).
- CDATA con STR_n -> el CDATA original.
- Lo demas (nombres de etiqueta y atributo, valores como
  @+id/res_id_1 o .pkg2.Cls3) se restaura por palabras: alias de
  simbolo, de recurso (con la forma con puntos de los estilos), terminos
  y STR_n. Los NEW_ quedan igual y se cuentan; un alias desconocido va a
  unknown_aliases y un compuesto sospechoso a suspicious.
- Comentarios conservados: como en Kotlin.
"""

from __future__ import annotations

import re

from ..android.codigo import tabla_restaurar
from ..lexer import TOKEN_COMMENT, TOKEN_IDENT, TOKEN_STRING
from ..restore import (
    NEW_PREFIX,
    WORD_RE,
    RestoreResult,
    _add_once,
    _alias_shape,
    _by_lower,
    _embedded_index,
    _normalize,
    _restore_comment,
)
from .xml_lexer import TOKEN_CDATA, TOKEN_TEXT, tokenize

STR_RE = re.compile(r"^STR_\d+$")
CDATA_ABRE = "<![CDATA["
CDATA_CIERRA = "]]>"
INCOMPLETOS = frozenset(("...", "resto igual", "existing code", "sin cambios"))


class _Tables:
    def __init__(self, mapping):
        self.by_word = {}
        for name in sorted(mapping.symbols):
            self.by_word[mapping.symbols[name]["alias"]] = name
        terms = {alias: term for term, alias in sorted(mapping.terms.items())}
        self.by_word.update(terms)
        for alias, original in tabla_restaurar(mapping, xml=True).items():
            self.by_word.setdefault(alias, original)
        self.strings = dict(mapping.strings)
        self.index = _embedded_index(_by_lower(self.by_word, {}))


def _palabra(palabra, tablas, result, linea) -> str:
    if palabra in tablas.by_word:
        return tablas.by_word[palabra]
    if palabra.startswith(NEW_PREFIX):
        result.new_names[palabra] = result.new_names.get(palabra, 0) + 1
        return palabra
    if STR_RE.match(palabra):
        literal = tablas.strings.get(palabra)
        if literal is None:
            _add_once(result.unknown_aliases, palabra)
            return palabra
        return _cuerpo(literal)
    if _alias_shape(palabra) is not None:
        _add_once(result.unknown_aliases, palabra)
        return palabra
    hit = tablas.index.lookup(palabra)
    if hit is not None:
        _, original, inicio, fin = hit
        result.suspicious.append({
            "token": palabra,
            "suggestion": palabra[:inicio] + original + palabra[fin:],
            "where": linea,
        })
    return palabra


def _palabras(texto, tablas, result, linea) -> str:
    return WORD_RE.sub(lambda m: _palabra(m.group(0), tablas, result, linea), texto)


def _cuerpo(literal: str) -> str:
    """Texto de un literal STR guardado con comillas dobles."""
    if len(literal) >= 2 and literal[0] == literal[-1] and literal[0] in "\"'":
        return literal[1:-1]
    return literal


def _string(texto, tablas, result, linea) -> str:
    comilla = texto[:1]
    cierra = len(texto) >= 2 and texto.endswith(comilla)
    cuerpo = texto[1:-1] if cierra else texto[1:]
    if STR_RE.match(cuerpo):
        nuevo = _palabra(cuerpo, tablas, result, linea)
    else:
        nuevo = _palabras(cuerpo, tablas, result, linea)
    return comilla + nuevo + (comilla if cierra else "")


def _cdata(texto, tablas, result, linea) -> str:
    cierra = texto.endswith(CDATA_CIERRA) and len(texto) >= len(CDATA_ABRE) + 3
    cuerpo = texto[len(CDATA_ABRE):-len(CDATA_CIERRA)] if cierra else texto[len(CDATA_ABRE):]
    if not STR_RE.match(cuerpo):
        return texto
    return CDATA_ABRE + _palabra(cuerpo, tablas, result, linea) + (CDATA_CIERRA if cierra else "")


def _incompletos(texto: str, avisos: list) -> None:
    """Advertencias de codigo incompleto (04 G) con comentarios de XML."""
    for numero, linea in enumerate(texto.split("\n"), 1):
        limpia = linea.strip()
        if limpia == "...":
            _add_once(avisos, "codigo incompleto (linea %d): ..." % numero)
        elif limpia.startswith("<!--") and limpia.endswith("-->"):
            if limpia[4:-3].strip() in INCOMPLETOS:
                _add_once(
                    avisos,
                    "codigo incompleto (linea %d): comentario de codigo omitido" % numero,
                )


def restaurar(text: str, mapping) -> RestoreResult:
    """Restaura un bloque XML de la IA (nunca lanza por su contenido)."""
    result = RestoreResult()
    if not text:
        return result
    tablas = _Tables(mapping)
    out = []
    linea = 1
    for token in tokenize(_normalize(text)):
        tipo = token.type
        if tipo == TOKEN_STRING:
            out.append(_string(token.text, tablas, result, linea))
        elif tipo in (TOKEN_IDENT, TOKEN_TEXT):
            out.append(_palabras(token.text, tablas, result, linea))
        elif tipo == TOKEN_CDATA:
            out.append(_cdata(token.text, tablas, result, linea))
        elif tipo == TOKEN_COMMENT:
            out.append(_restore_comment(token.text, tablas.by_word, tablas.strings, result))
        else:
            out.append(token.text)
        linea += token.text.count("\n")
    result.text = "".join(out)
    _incompletos(result.text, result.warnings)
    return result
