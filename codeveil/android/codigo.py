"""Lado del codigo de Android (etapa 11, 04_I): R.<tipo>.<nombre> y el
contexto que comparten el XML y los plugins de acceso a vistas.

R.<tipo>.<nombre> (R.id.tv_nombre, R.layout.activity_carrito) usa el
alias de recurso res_<tipo>_<n>, el MISMO que el XML (@+id/tv_nombre,
el archivo activity_carrito.xml), aunque el XML no venga en el envio:
el mapa del chat lo recuerda. Es comun a Android, no depende de como se
accede a las vistas. android.R.* y el R de una biblioteca permitida
(com.google.android.material.R) quedan igual.
"""

from __future__ import annotations

from ..lexer import TOKEN_IDENT, TOKEN_PUNCT
from . import acceso_vistas, datos, recursos


class Contexto:
    """Lo que necesitan las reglas de Android durante un envio."""

    def __init__(self, mapping, allowlist, symbols, options, report, plugins, conocidos):
        self.mapping = mapping
        self.allowlist = allowlist
        self.symbols = symbols
        self.options = options
        self.report = report
        self.plugins = plugins
        # Recursos del XML de este envio (escaneo previo): tipo -> [nombre].
        self.conocidos = conocidos
        self._indices = {}

    def recurso(self, tipo: str, nombre: str) -> str:
        """Alias del recurso (los NEW_ quedan igual)."""
        return self.mapping.ensure_resource(tipo, nombre)

    def nombres(self, tipo: str) -> list:
        """Recursos conocidos de un tipo: los del mapa y los del envio."""
        vistos = list(self.mapping.recursos.nombres(tipo))
        for nombre in self.conocidos.get(tipo, ()):
            clave = recursos.clave(nombre)
            if clave not in vistos:
                vistos.append(clave)
        return vistos

    def indice(self, tipo: str, forma) -> dict:
        """forma(nombre) -> nombre de los recursos conocidos de un tipo.

        Se recalcula solo si cambia la cantidad de recursos conocidos.
        """
        nombres = self.nombres(tipo)
        llave = (tipo, forma)
        guardado = self._indices.get(llave)
        if guardado is None or guardado[0] != len(nombres):
            tabla = {}
            for nombre in nombres:
                tabla.setdefault(forma(nombre), nombre)
            guardado = (len(nombres), tabla)
            self._indices[llave] = guardado
        return guardado[1]


def es_android(lenguajes_envio) -> bool:
    """True si algun bloque del envio es de un lenguaje Android."""
    return any(getattr(lenguaje, "android", False) for lenguaje in lenguajes_envio)


def _nombres_r_que_quedan(lenguajes_envio, tokens_envio, allowlist) -> set:
    """Nombres de R.<tipo>.<nombre> que quedan igual (android.R.id.home,
    R.style.Theme_MaterialComponents, el R de una biblioteca) y formas
    derivadas de un NEW_ (NEWTvAviso): no se ofuscan ni cuentan como
    fuga."""
    nombres = set()
    for lenguaje, tokens in zip(lenguajes_envio, tokens_envio):
        if not lenguaje.android or lenguaje.ofuscar_bloque is not None:
            continue
        for indice, token in enumerate(tokens):
            if token.type == TOKEN_IDENT and token.text.startswith("NEW"):
                if acceso_vistas.forma(token.text) == "nuevo":
                    nombres.add(token.text)
            if token.text != "R":
                continue
            forma = forma_r(tokens, indice)
            if forma is not None and queda_r(tokens, indice, forma, allowlist):
                nombres.add(forma[1])
    return nombres


def ampliar_allowlist(allowlist, lenguajes_envio, tokens_envio=()):
    """Allowlist de un envio con Android: deja `android`, los tipos de
    recurso (R.drawable), los nombres estandar de archivo (strings.xml),
    los nombres de R.* que quedan igual y los nombres del framework de
    los plugins activos (findViewById, inflate...)."""
    if not es_android(lenguajes_envio):
        return allowlist
    nombres = {"android"} | set(recursos.TIPOS) | set(recursos.ARCHIVOS_ESTANDAR)
    nombres |= _nombres_r_que_quedan(lenguajes_envio, tokens_envio, allowlist)
    allowlist = allowlist.con_extra("android", sorted(nombres))
    return allowlist.con_extra("acceso_vistas", sorted(acceso_vistas.nombres_framework()))


def crear_contexto(mapping, allowlist, symbols, options, report, bloques, langs, tokens):
    """Contexto del envio, o None si no hay bloques de Android.

    Hace el escaneo previo de los recursos de los bloques XML para que
    el codigo los reconozca aunque el XML venga despues en el envio.
    """
    if not es_android(langs):
        return None
    conocidos = {}
    for bloque, lenguaje, lista in zip(bloques, langs, tokens):
        if lenguaje.recursos is None:
            continue
        for tipo, nombre in lenguaje.recursos(lista, bloque.filename):
            nombres = conocidos.setdefault(tipo, [])
            if nombre not in nombres:
                nombres.append(nombre)
    plugins = acceso_vistas.activos()
    return Contexto(mapping, allowlist, symbols, options, report, plugins, conocidos)


def _es(token, tipo: str, texto: str = None) -> bool:
    return token.type == tipo and (texto is None or token.text == texto)


def _calificador(tokens, indice: int) -> str:
    """Ruta con puntos antes de R (com.x.R -> "com.x"), o "" si no hay."""
    partes = []
    posicion = indice - 1
    while posicion >= 1 and _es(tokens[posicion], TOKEN_PUNCT, "."):
        anterior = tokens[posicion - 1]
        if anterior.type != TOKEN_IDENT:
            break
        partes.insert(0, anterior.text)
        posicion -= 2
    return ".".join(partes)


def forma_r(tokens, indice: int):
    """(tipo, nombre) si tokens[indice:] es R.<tipo>.<nombre>; si no None."""
    if indice + 4 >= len(tokens) or tokens[indice].text != "R":
        return None
    punto1, tipo, punto2, nombre = tokens[indice + 1:indice + 5]
    if not (
        _es(punto1, TOKEN_PUNCT, ".") and _es(punto2, TOKEN_PUNCT, ".")
        and _es(tipo, TOKEN_IDENT) and _es(nombre, TOKEN_IDENT)
        and tipo.text in recursos.TIPOS
    ):
        return None
    return tipo.text, nombre.text


def queda_r(tokens, indice: int, forma, allowlist) -> bool:
    """True si R.<tipo>.<nombre> queda igual: android.R, el R de una
    biblioteca permitida o un nombre que el XML tambien deja."""
    calificador = _calificador(tokens, indice)
    if calificador == "android":
        return True
    if calificador and allowlist.keeps_package(calificador + ".R"):
        return True
    return not datos.se_ofusca(*forma)


def regla_r(tokens, indice: int, ctx):
    """(texto, siguiente) para R.<tipo>.<nombre> en tokens[indice]; None si
    no es esa forma."""
    forma = forma_r(tokens, indice)
    if forma is None:
        return None
    tipo, nombre = forma
    if not queda_r(tokens, indice, forma, ctx.allowlist):
        nombre = ctx.recurso(tipo, nombre)
    return "R.%s.%s" % (tipo, nombre), indice + 5


class Kotlin:
    """Gancho de obfuscate para los IDENT de un bloque Kotlin con Android."""

    def __init__(self, ctx):
        self.ctx = ctx

    def ident(self, tokens, indice: int):
        """(texto, siguiente) si una regla de Android aplica; si no None."""
        hecho = regla_r(tokens, indice, self.ctx)
        if hecho is not None:
            return hecho
        for plugin in self.ctx.plugins:
            texto = plugin.ofuscar_ident(tokens, indice, self.ctx)
            if texto is not None:
                return texto, indice + 1
        return None

    def ident_import(self, tokens, indice: int):
        """Ultimo segmento de un import (ActivityCarritoBinding)."""
        hecho = self.ident(tokens, indice)
        return None if hecho is None else hecho[0]


def tabla_restaurar(mapping, xml: bool = False) -> dict:
    """alias -> original de los recursos y de las formas derivadas de los
    plugins activos (vacia si el mapa no tiene recursos)."""
    if mapping.recursos.vacio():
        return {}
    tabla = mapping.recursos.tabla(xml)
    for alias, original in acceso_vistas.alias_restaurar(mapping).items():
        tabla.setdefault(alias, original)
    return tabla
