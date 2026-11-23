"""Recorrido de los tokens de un bloque XML (etapa 11, 04_I).

Sigue etiquetas, atributos y texto con una pila de etiquetas abiertas y
aplica las reglas de xml_reglas sobre un sumidero (ofuscar o escanear).
Devuelve el texto resultante; los tokens que no son nombres, valores,
texto, CDATA ni comentarios quedan igual.
"""

from __future__ import annotations

from ..lexer import TOKEN_COMMENT, TOKEN_IDENT, TOKEN_PUNCT, TOKEN_STRING, TOKEN_WS
from . import xml_reglas as reglas
from .xml_lexer import TOKEN_CDATA, TOKEN_TEXT

CDATA_ABRE = "<![CDATA["
CDATA_CIERRA = "]]>"


def atributos_de_etiqueta(tokens, inicio: int) -> dict:
    """nombre -> cuerpo (sin comillas) de los atributos de la etiqueta
    que empieza en tokens[inicio] (justo despues del nombre)."""
    atributos = {}
    nombre = None
    indice = inicio
    while indice < len(tokens):
        token = tokens[indice]
        if token.type == TOKEN_PUNCT and token.text in (">", "<"):
            break
        if token.type == TOKEN_IDENT:
            nombre = token.text
        elif token.type == TOKEN_STRING and nombre is not None:
            atributos.setdefault(nombre, _partir_comillas(token.text)[1])
            nombre = None
        indice += 1
    return atributos


def _partir_comillas(texto: str):
    """(comilla, cuerpo, cierra) de un STRING de XML."""
    comilla = texto[:1]
    if len(texto) >= 2 and texto.endswith(comilla):
        return comilla, texto[1:-1], True
    return comilla, texto[1:], False


def raiz(tokens) -> str:
    """Nombre de la etiqueta raiz del documento, o ""."""
    for indice, token in enumerate(tokens[:-1]):
        if token.type == TOKEN_PUNCT and token.text == "<":
            siguiente = tokens[indice + 1]
            if siguiente.type == TOKEN_IDENT:
                return siguiente.text
    return ""


class Traversal:
    """Estado del recorrido de un bloque XML."""

    def __init__(self, sink):
        self.sink = sink
        self.pila = []
        self.en_etiqueta = False
        self.esperando_nombre = False
        self.cierre = False
        self.etiqueta = None
        self.padre = None
        self.atributo = None
        self.atributos = {}
        self.anterior = None

    def recorrer(self, tokens) -> str:
        salida = []
        for indice, token in enumerate(tokens):
            salida.append(self._token(tokens, indice, token))
            if token.type != TOKEN_WS:
                self.anterior = token
        return "".join(salida)

    def _token(self, tokens, indice, token) -> str:
        tipo, texto = token.type, token.text
        if tipo == TOKEN_PUNCT:
            return self._puntuacion(texto)
        if tipo == TOKEN_IDENT and self.en_etiqueta:
            return self._nombre(tokens, indice, texto)
        if tipo == TOKEN_STRING and self.en_etiqueta:
            return self._valor_atributo(texto)
        if tipo == TOKEN_TEXT:
            padre = self.pila[-2] if len(self.pila) >= 2 else None
            etiqueta = self.pila[-1] if self.pila else None
            return reglas.valor(texto, None, etiqueta, padre, {}, self.sink)
        if tipo == TOKEN_CDATA:
            return self._cdata(texto)
        if tipo == TOKEN_COMMENT:
            return self.sink.comentario(texto)
        return texto

    def _puntuacion(self, texto: str) -> str:
        if texto == "<":
            self.en_etiqueta = True
            self.esperando_nombre = True
            self.cierre = False
            self.etiqueta = None
            self.atributo = None
        elif texto == "/" and self.esperando_nombre:
            self.cierre = True
        elif texto == ">" and self.en_etiqueta:
            self._fin_etiqueta()
        return texto

    def _fin_etiqueta(self) -> None:
        autocierre = (
            self.anterior is not None
            and self.anterior.type == TOKEN_PUNCT
            and self.anterior.text == "/"
        )
        if self.etiqueta and not self.cierre and not autocierre:
            self.pila.append(self.etiqueta)
        self.en_etiqueta = False
        self.esperando_nombre = False

    def _nombre(self, tokens, indice, texto: str) -> str:
        if not self.esperando_nombre:
            self.atributo = texto
            return reglas.nombre_atributo(texto, self.sink)
        self.esperando_nombre = False
        self.etiqueta = texto
        if self.cierre:
            if texto in self.pila:
                del self.pila[len(self.pila) - 1 - self.pila[::-1].index(texto):]
        else:
            self.padre = self.pila[-1] if self.pila else None
            self.atributos = atributos_de_etiqueta(tokens, indice + 1)
        return reglas.nombre_etiqueta(texto, self.sink)

    def _valor_atributo(self, texto: str) -> str:
        comilla, cuerpo, cierra = _partir_comillas(texto)
        atributo = self.atributo or ""
        self.atributo = None
        nuevo = reglas.valor(
            cuerpo, atributo, self.etiqueta, self.padre, self.atributos, self.sink
        )
        return comilla + nuevo + (comilla if cierra else "")

    def _cdata(self, texto: str) -> str:
        if not texto.endswith(CDATA_CIERRA) or len(texto) < len(CDATA_ABRE) + 3:
            cuerpo = texto[len(CDATA_ABRE):]
            if not reglas.tiene_alnum(cuerpo):
                return texto
            return CDATA_ABRE + self.sink.string(cuerpo)
        cuerpo = texto[len(CDATA_ABRE):-len(CDATA_CIERRA)]
        if not reglas.tiene_alnum(cuerpo):
            return texto
        return CDATA_ABRE + self.sink.string(cuerpo) + CDATA_CIERRA


def recorrer(tokens, sink) -> str:
    """Aplica las reglas de XML a los tokens con el sumidero dado."""
    return Traversal(sink).recorrer(tokens)
