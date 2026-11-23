"""Plugin View Binding (etapa 11, 04_I).

View Binding genera, por cada layout, una clase y un campo por id:

- id del XML -> campo: tv_nombre_mascota -> tvNombreMascota (se parte
  en "_", el primer trozo queda igual y los demas con mayuscula
  inicial; NEW_tv_aviso -> NEWTvAviso).
- layout -> clase: activity_carrito.xml -> ActivityCarritoBinding (cada
  trozo con mayuscula inicial, mas "Binding").

El lado Kotlin usa la MISMA conversion aplicada al alias del XML, asi la
IA ve algo coherente y restaurable:

    @+id/tv_nombre  -> @+id/res_id_3     binding.tvNombre -> binding.resId3
    activity_carrito.xml -> res_layout_2.xml
    ActivityCarritoBinding -> ResLayout2Binding

En Kotlin se reconoce un campo de binding si el receptor inmediato
termina en "binding" (binding.x, _binding!!.x, itemBinding.x) o si el
nombre es la forma de un id conocido (del XML del envio o del mapa del
chat). Una clase XxxBinding se reconoce por la forma. Las formas NEW
(NEWTvAviso) quedan igual.
"""

from __future__ import annotations

import re

from ...lexer import TOKEN_IDENT
from . import AccesoVistas

SUFIJO = "Binding"
# Miembros de las clases Binding que no son vistas.
NO_CAMPOS = frozenset((
    "root", "lifecycleOwner", "executePendingBindings", "invalidateAll",
    "unbind", "hasPendingBindings",
))
CAMPO_ALIAS_RE = re.compile(r"^res[A-Z][a-z]+\d+$")
CLASE_ALIAS_RE = re.compile(r"^Res[A-Z][a-z]+\d+Binding$")
# Campo de un id NEW_ (NEW_tv_aviso -> NEWTvAviso) o su clase de layout.
NUEVO_RE = re.compile(r"^NEW[A-Z0-9][A-Za-z0-9]*$")


def _mayuscula(parte: str) -> str:
    return parte[:1].upper() + parte[1:]


def campo(id_recurso: str) -> str:
    """Campo de View Binding de un id: tv_nombre -> tvNombre."""
    partes = id_recurso.split("_")
    if len(partes) == 1:
        return id_recurso
    return partes[0] + "".join(_mayuscula(parte) for parte in partes[1:])


def clase(layout: str) -> str:
    """Clase de View Binding de un layout: activity_carrito ->
    ActivityCarritoBinding."""
    return "".join(_mayuscula(parte) for parte in layout.split("_")) + SUFIJO


def id_de_campo(nombre: str):
    """Id en snake_case de un campo (tvNombre -> tv_nombre), solo si la
    conversion de ida lo reproduce exacto; si no None."""
    if not nombre[:1].islower():
        return None
    snake = re.sub(r"[A-Z]", lambda m: "_" + m.group(0).lower(), nombre)
    return snake if campo(snake) == nombre else None


def layout_de_clase(nombre: str):
    """Layout de una clase Binding (ActivityCarritoBinding ->
    activity_carrito), solo si la conversion de ida lo reproduce."""
    base = nombre[: -len(SUFIJO)]
    if not base[:1].isupper():
        return None
    snake = re.sub(r"(?<!^)[A-Z]", lambda m: "_" + m.group(0), base).lower()
    return snake if clase(snake) == nombre else None


def _receptores(tokens, indice: int) -> list:
    """Receptores de un acceso a.b?.c!!.x, del inmediato hacia atras."""
    nombres = []
    posicion = indice - 1
    while len(nombres) < 4 and posicion >= 1 and tokens[posicion].text == ".":
        posicion -= 1
        while posicion >= 0 and tokens[posicion].text in ("?", "!"):
            posicion -= 1
        if posicion < 0 or tokens[posicion].type != TOKEN_IDENT:
            break
        nombres.append(tokens[posicion].text)
        posicion -= 1
    return nombres


def _es_binding(nombre: str) -> bool:
    return nombre.lower().endswith("binding")


def _es_llamada(tokens, indice: int) -> bool:
    siguiente = indice + 1
    return siguiente < len(tokens) and tokens[siguiente].text in ("(", "<")


def _declarado(symbols: dict, nombre: str) -> bool:
    entrada = symbols.get(nombre)
    return entrada is not None and entrada[0] >= 3


class ViewBinding(AccesoVistas):
    nombre = "view_binding"
    # Incluye el nombre convencional de la variable (binding): no es
    # sensible y le dice a la IA que es el objeto de View Binding.
    nombres_framework = frozenset((
        "_binding", "bind", "binding", "buildFeatures", "inflate",
        "layoutInflater", "root", "ViewBinding", "viewBinding",
        "ViewDataBinding",
    ))

    def ofuscar_ident(self, tokens, indice, ctx):
        nombre = tokens[indice].text
        if not nombre or nombre.startswith("NEW") or "`" in nombre:
            return None
        if nombre.endswith(SUFIJO) and len(nombre) > len(SUFIJO):
            return self._clase(nombre, ctx)
        if not nombre[:1].islower() or _es_llamada(tokens, indice):
            return None
        return self._campo(tokens, indice, nombre, ctx)

    def _clase(self, nombre, ctx):
        layout = ctx.indice("layout", clase).get(nombre)
        if layout is None:
            if ctx.allowlist.keeps(nombre):
                return None
            layout = layout_de_clase(nombre)
            if layout is None:
                return None
        return clase(ctx.recurso("layout", layout))

    def _campo(self, tokens, indice, nombre, ctx):
        receptores = _receptores(tokens, indice)
        conocido = ctx.indice("id", campo).get(nombre)
        if receptores and _es_binding(receptores[0]):
            if nombre in NO_CAMPOS:
                return None
            if conocido is None:
                if ctx.allowlist.keeps(nombre):
                    return None
                conocido = id_de_campo(nombre)
                if conocido is None:
                    return None
            return campo(ctx.recurso("id", conocido))
        if conocido is None or conocido == nombre:
            return None
        if receptores and not any(_es_binding(r) for r in receptores):
            return None
        if not receptores and (ctx.allowlist.keeps(nombre) or _declarado(ctx.symbols, nombre)):
            return None
        return campo(ctx.recurso("id", conocido))

    def alias_restaurar(self, mapping) -> dict:
        tabla = {}
        for id_recurso in mapping.recursos.nombres("id"):
            alias = mapping.resource_alias("id", id_recurso)
            tabla[campo(alias)] = campo(id_recurso)
        for layout in mapping.recursos.nombres("layout"):
            alias = mapping.resource_alias("layout", layout)
            tabla[clase(alias)] = clase(layout)
        return tabla

    def alias_prosa(self, mapping, palabra):
        if palabra.endswith(SUFIJO):
            for layout in mapping.recursos.nombres("layout"):
                if clase(layout) == palabra:
                    return clase(mapping.resource_alias("layout", layout))
            return None
        for id_recurso in mapping.recursos.nombres("id"):
            if "_" in id_recurso and campo(id_recurso) == palabra:
                return campo(mapping.resource_alias("id", id_recurso))
        return None

    def es_alias(self, nombre) -> bool:
        return bool(CAMPO_ALIAS_RE.match(nombre) or CLASE_ALIAS_RE.match(nombre))

    def es_nuevo(self, nombre) -> bool:
        return NUEVO_RE.match(nombre) is not None


PLUGIN = ViewBinding()
