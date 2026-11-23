"""Recursos de Android: tipos, forma de los alias y nombres (etapa 11).

Un recurso del proyecto (R.id.tv_nombre, @string/saludo, el archivo
activity_carrito.xml) se identifica por (tipo, nombre). Su alias es
`res_<tipo>_<n>` con un contador por tipo: res_id_1, res_string_1,
res_layout_1. El tipo es el nombre del tipo de recurso de Android (no
dice nada del proyecto) y el numero no sugiere significado. El alias es
un nombre de recurso valido (minusculas, digitos y guion bajo), asi que
sirve igual en el XML y en R.<tipo>.<alias>.

Solo los estilos pueden llevar puntos (Theme.Tienda); en R se escriben
con guion bajo (R.style.Theme_Tienda). La clave de un recurso es su
forma de R (puntos -> guion bajo); el mapa recuerda la forma con puntos
para restaurar el XML.

Modulo sin dependencias del resto del paquete (lo usa mapping.py).
"""

from __future__ import annotations

import re

# Tipos de recurso de Android (R.<tipo>).
TIPOS = frozenset((
    "anim", "animator", "array", "attr", "bool", "color", "dimen",
    "drawable", "font", "fraction", "id", "integer", "interpolator",
    "layout", "menu", "mipmap", "navigation", "plurals", "raw", "string",
    "style", "styleable", "transition", "xml",
))
# Orden para elegir un alias cuando el mismo nombre existe en varios
# tipos y se busca sin tipo (prosa del prompt).
PRIORIDAD = (
    "id", "layout", "string", "drawable", "color", "dimen", "style",
    "menu", "navigation", "attr", "array", "plurals", "integer", "bool",
    "mipmap", "font", "raw", "xml", "anim", "animator", "interpolator",
    "transition", "fraction", "styleable",
)

# Nombres estandar de archivos (de valores y el manifiesto): no son
# recursos y quedan igual.
ARCHIVOS_ESTANDAR = frozenset((
    "AndroidManifest", "arrays", "attrs", "bools", "colors", "dimens", "ids",
    "integers", "plurals", "strings", "styles", "themes", "values",
))

ALIAS_RE = re.compile(r"^res_([a-z]+)_(\d+)$")
NOMBRE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*$")
NEW_PREFIX = "NEW_"


def alias(tipo: str, numero: int) -> str:
    """Alias de recurso: res_<tipo>_<n>."""
    return "res_%s_%d" % (tipo, numero)


def parse(texto: str):
    """(tipo, numero) si texto tiene forma de alias de recurso; si no None."""
    encontrado = ALIAS_RE.match(texto or "")
    if encontrado is None or encontrado.group(1) not in TIPOS:
        return None
    return encontrado.group(1), int(encontrado.group(2))


def clave(nombre: str) -> str:
    """Forma de R de un nombre de recurso (puntos -> guion bajo)."""
    return nombre.replace(".", "_")


def es_nombre(nombre: str) -> bool:
    """True si nombre puede ser un nombre de recurso (con puntos: estilos)."""
    return NOMBRE_RE.match(nombre or "") is not None


def es_nuevo(nombre: str) -> bool:
    """Los nombres NEW_ de la IA nunca se ofuscan."""
    return (nombre or "").startswith(NEW_PREFIX)


def segmentos_estilo(nombre: str) -> list:
    """Segmentos de un nombre de estilo (separados por punto o guion bajo)."""
    return [parte for parte in re.split(r"[._]", nombre or "") if parte]


def estilo_de_biblioteca(nombre: str, palabras) -> bool:
    """True si todos los segmentos del estilo son palabras de biblioteca
    (Theme.MaterialComponents.DayNight): ese estilo no se ofusca.

    La misma regla vale con puntos (XML) y con guion bajo (R.style), asi
    los dos lados deciden igual.
    """
    partes = segmentos_estilo(nombre)
    return bool(partes) and all(parte in palabras for parte in partes)
