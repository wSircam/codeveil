"""Definicion de XML de Android (etapa 11, 04_I): layouts y recursos.

Lexer propio en xml_lexer.py; las reglas (que se deja y que se ofusca)
en xml_reglas.py, aplicadas por xml_recorrido.py sobre un sumidero:
Scanner (aqui) para el escaneo previo, los recursos del envio y las
fugas, y Obfuscator (xml_ofuscar.py) para ofuscar. La restauracion esta
en xml_restaurar.py.

La allowlist de XML reutiliza las listas de Android de Kotlin
(data/base/kotlin) y agrega las de data/base/xml (atributos, valores
tecnicos y palabras de estilos). Los modulos que dependen del resto del
paquete se importan al usarse (evita ciclos con allowlist y restore).
"""

from __future__ import annotations

import re

from . import Language
from .kotlin import KOTLIN
from .xml_lexer import tokenize


class Scanner:
    """Sumidero que no cambia nada y anota lo que se ofuscaria."""

    def __init__(self, allowlist=None):
        self.allowlist = allowlist
        self.primeros = KOTLIN.primeros_segmentos
        self.nombres = []
        self.recursos = []
        self.simbolos = {}

    def _anotar(self, nombre: str) -> None:
        if nombre not in self.nombres:
            self.nombres.append(nombre)

    def keeps_package(self, ruta: str) -> bool:
        return self.allowlist is not None and self.allowlist.keeps_package(ruta)

    def recurso(self, tipo: str, nombre: str) -> str:
        self._anotar(nombre)
        if (tipo, nombre) not in self.recursos:
            self.recursos.append((tipo, nombre))
        return nombre

    def ident(self, nombre: str, kind: str) -> str:
        self._anotar(nombre)
        self.simbolos.setdefault(nombre, (2, kind))
        return nombre

    def paquete(self, nombre: str) -> str:
        self._anotar(nombre)
        self.simbolos.setdefault(nombre, (0, "pkg"))
        return nombre

    def string(self, cuerpo: str) -> str:
        return cuerpo

    def comentario(self, texto: str) -> str:
        return texto

    def plugin_valor(self, atributo, cuerpo):
        return None


def _escanear(tokens, allowlist=None) -> Scanner:
    from . import xml_recorrido

    escaner = Scanner(allowlist)
    xml_recorrido.recorrer(tokens, escaner)
    return escaner


def _scan_symbols(tokens) -> dict:
    """Clases (Cls), metodos de onClick (fn) y paquetes (pkg) del XML."""
    return dict(_escanear(tokens).simbolos)


def _nombres_fuga(tokens, allowlist) -> list:
    """Nombres originales del XML a vigilar en el escaneo de fugas."""
    return _escanear(tokens, allowlist).nombres


def _recursos(tokens, filename) -> list:
    """(tipo, nombre) de los recursos del bloque, incluido el archivo."""
    from .xml_ofuscar import tipo_de_archivo

    lista = list(_escanear(tokens).recursos)
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    tipo = tipo_de_archivo(tokens)
    if tipo is not None and (tipo, stem) not in lista:
        lista.append((tipo, stem))
    return lista


def _ofuscar_bloque(tokens, ctx) -> str:
    from .xml_ofuscar import ofuscar

    return ofuscar(tokens, ctx, XML)


def _ofuscar_nombre(filename, tokens, ctx) -> str:
    from .xml_ofuscar import ofuscar_nombre

    return ofuscar_nombre(filename, tokens, ctx)


def _restaurar_bloque(text, mapping):
    from .xml_restaurar import restaurar

    return restaurar(text, mapping)


XML = Language(
    id="xml",
    extensiones=(".xml",),
    etiquetas=("xml",),
    tokenize=tokenize,
    scan_symbols=_scan_symbols,
    datos="xml",
    listas=(
        ("android", "../kotlin/android.txt"),
        ("libs", "../kotlin/libs.txt"),
        ("android_xml", "atributos.txt"),
        ("android_xml", "valores.txt"),
        ("android_xml", "estilos.txt"),
    ),
    prefijos_paquete="../kotlin/prefijos_paquete.txt",
    sentencias_ruta=(),
    primeros_segmentos=KOTLIN.primeros_segmentos,
    import_por_allowlist=False,
    import_tipos=frozenset(),
    comentario_linea="<!--",
    comentario_bloque=("<!--", "-->"),
    # XML no tiene interpolacion: nunca coincide.
    interpolacion=re.compile(r"(?!)"),
    android=True,
    ofuscar_bloque=_ofuscar_bloque,
    ofuscar_nombre=_ofuscar_nombre,
    restaurar_bloque=_restaurar_bloque,
    nombres_fuga=_nombres_fuga,
    recursos=_recursos,
)
