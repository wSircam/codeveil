"""Listas de data/base/xml para las reglas de Android (etapa 11).

- atributos.txt: nombres locales de atributos conocidos (android:,
  app:, tools: y sin namespace). Un app: que no esta aqui se ofusca.
- valores.txt: valores tecnicos (match_parent, gone, textPassword...).
- estilos.txt: segmentos de estilos y temas de biblioteca.

Las tres listas tambien se cargan en la allowlist cuando el envio trae
un bloque XML (ver lenguajes/xml.py); aqui se leen una sola vez para
decidir que es tecnico dentro del XML.
"""

from __future__ import annotations

import os

from ..allowlist import _read_names
from . import recursos

_CARPETA = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "base", "xml"
)
_CACHE = {}


def _lista(nombre: str) -> frozenset:
    lista = _CACHE.get(nombre)
    if lista is None:
        lista = frozenset(_read_names(os.path.join(_CARPETA, nombre)))
        _CACHE[nombre] = lista
    return lista


def atributos() -> frozenset:
    return _lista("atributos.txt")


def valores() -> frozenset:
    return _lista("valores.txt")


def estilos() -> frozenset:
    return _lista("estilos.txt")


def se_ofusca(tipo: str, nombre: str) -> bool:
    """Decision comun al XML y a R.<tipo>.<nombre> (04_I): un recurso se
    ofusca salvo NEW_, un estilo de biblioteca o un attr conocido."""
    if recursos.es_nuevo(nombre):
        return False
    if tipo == "style" and recursos.estilo_de_biblioteca(nombre, estilos()):
        return False
    if tipo == "attr" and nombre in atributos():
        return False
    return True
