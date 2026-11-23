"""Ofuscacion de un bloque XML de Android (etapa 11, 04_I).

El sumidero Obfuscator hace el trabajo de mapa para las reglas de
xml_reglas: recursos -> res_<tipo>_<n>, clases y metodos -> el mismo
Cls/fn que en Kotlin, segmentos de paquete -> pkgN, texto -> STR_n
(con el mismo literal entre comillas dobles que un string de Kotlin,
asi "Hola" tiene un solo alias en los dos lados). Los comentarios se
eliminan salvo los que empiezan con el marcador (<!--@ia ... -->), que
se procesan como prosa.

El nombre de archivo de un layout (activity_carrito.xml) se ofusca con
el alias del recurso (res_layout_2.xml), el mismo de R.layout.
"""

from __future__ import annotations

from ..android.recursos import ARCHIVOS_ESTANDAR
from ..obfuscate import SENTINEL, _clean_sentinels
from ..textproc import transform_prose
from . import xml_recorrido
from .xml_reglas import IDENT_RE

# Etiqueta raiz -> tipo de recurso del archivo (la carpeta no viaja).
RAIZ_TIPO = {
    "menu": "menu", "navigation": "navigation", "selector": "drawable",
    "shape": "drawable", "vector": "drawable", "layer-list": "drawable",
    "ripple": "drawable", "animated-vector": "drawable", "inset": "drawable",
    "bitmap": "drawable", "level-list": "drawable", "transition": "drawable",
    "animated-selector": "drawable", "clip": "drawable", "scale": "drawable",
    "rotate": "drawable", "nine-patch": "drawable", "adaptive-icon": "mipmap",
    "font-family": "font", "set": "anim", "objectAnimator": "animator",
    "PreferenceScreen": "xml", "paths": "xml", "MotionScene": "xml",
    "network-security-config": "xml",
}
MANIFEST = "androidmanifest.xml"


class Obfuscator:
    """Sumidero que ofusca con el mapa del chat."""

    def __init__(self, ctx, lenguaje):
        self.ctx = ctx
        self.primeros = lenguaje.primeros_segmentos

    def keeps_package(self, ruta: str) -> bool:
        return self.ctx.allowlist.keeps_package(ruta)

    def recurso(self, tipo: str, nombre: str) -> str:
        return self.ctx.recurso(tipo, nombre)

    def ident(self, nombre: str, kind: str) -> str:
        if self.ctx.allowlist.keeps(nombre):
            return nombre
        entrada = self.ctx.symbols.get(nombre)
        return self.ctx.mapping.ensure_symbol(nombre, entrada[1] if entrada else kind)

    def paquete(self, nombre: str) -> str:
        return self.ctx.mapping.ensure_symbol(nombre, "pkg")

    def string(self, cuerpo: str) -> str:
        self.ctx.report.strings_total += 1
        return self.ctx.mapping.ensure_string('"%s"' % cuerpo)

    def comentario(self, texto: str) -> str:
        prefijo = "<!--" + self.ctx.options.comment_marker
        if not texto.startswith(prefijo):
            return SENTINEL
        cuerpo = texto[len(prefijo):]
        cierre = "-->" if cuerpo.endswith("-->") else ""
        if cierre:
            cuerpo = cuerpo[:-3]
        ctx = self.ctx
        return prefijo + transform_prose(
            cuerpo, ctx.mapping, ctx.allowlist, ctx.options, ctx.report
        ) + cierre

    def plugin_valor(self, atributo, cuerpo):
        for plugin in self.ctx.plugins:
            hecho = plugin.ofuscar_valor_xml(atributo, cuerpo, self.ctx)
            if hecho is not None:
                return hecho
        return None


def ofuscar(tokens, ctx, lenguaje) -> str:
    """Texto ofuscado de un bloque XML."""
    texto = xml_recorrido.recorrer(tokens, Obfuscator(ctx, lenguaje))
    return _clean_sentinels(texto)


def tipo_de_archivo(tokens):
    """Tipo de recurso del archivo segun su raiz; None si es de valores."""
    raiz = xml_recorrido.raiz(tokens)
    if raiz == "resources":
        return None
    return RAIZ_TIPO.get(raiz, "layout")


def ofuscar_nombre(filename: str, tokens, ctx):
    """Nombre de archivo ofuscado de un bloque XML."""
    indice = filename.rfind(".")
    stem, ext = (filename[:indice], filename[indice:]) if indice > 0 else (filename, ".xml")
    if filename.lower() == MANIFEST or stem.startswith("NEW_"):
        return filename
    tipo = tipo_de_archivo(tokens)
    if tipo is None and stem in ARCHIVOS_ESTANDAR:
        return filename
    if tipo is None or not IDENT_RE.match(stem):
        obfuscated = ctx.mapping.next_file_alias() + ext
    else:
        obfuscated = ctx.recurso(tipo, stem) + ext
    return ctx.mapping.ensure_file(filename, obfuscated)
