"""Reglas de XML de Android (etapa 11, 04_I): que se deja y que se ofusca.

Las reglas son funciones puras sobre un "sumidero" que hace el trabajo
de mapa: el de ofuscar (xml_ofuscar.Obfuscator) devuelve alias y el de
escanear (xml.Scanner) devuelve el mismo nombre y lo anota. Asi el
escaneo previo, las fugas y la ofuscacion deciden exactamente igual.

Metodos del sumidero: recurso(tipo, nombre), ident(nombre, kind),
paquete(nombre), string(cuerpo), comentario(texto),
plugin_valor(atributo, cuerpo), keeps_package(ruta) y primeros
(primer segmento de ruta que se deja: com, org, ...).
"""

from __future__ import annotations

import re

from ..android import datos, recursos

IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
REF_RE = re.compile(
    r"^@(\+?)(\*?)(?:([A-Za-z_][\w.]*):)?([a-z]+)/([A-Za-z_][A-Za-z0-9_.]*)$"
)
ATTR_REF_RE = re.compile(r"^\?(\*?)(?:([A-Za-z_][\w.]*):)?(attr/)?([A-Za-z_]\w*)$")
CLASE_RE = re.compile(r"^\.?[A-Za-z_]\w*(?:[.$][A-Za-z_]\w*)*$")
NUM_RE = re.compile(
    r"^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?(?:dp|dip|sp|px|pt|mm|in|%p|%|f)?$"
)
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{3,8}$")
RATIO_RE = re.compile(r"^(?:[HWhw],)?\s*\d+(?:\.\d+)?:\d+(?:\.\d+)?$")

# URLs de namespace que se dejan (y que el escaneo de fugas exime).
URLS_NS = frozenset((
    "http://schemas.android.com/apk/res/android",
    "http://schemas.android.com/apk/res-auto",
    "http://schemas.android.com/tools",
))
NS_CONOCIDOS = frozenset(("android", "app", "tools"))
NS_FRAMEWORK = frozenset(("android", "tools"))
# Atributos cuyo valor es una clase (mismo Cls y pkg que en Kotlin).
ATRIBUTOS_CLASE = frozenset((
    "tools:context", "class", "android:name", "app:layoutManager",
    "app:layout_behavior", "android:targetClass", "app:actionViewClass",
    "app:actionProviderClass", "android:fragment", "app:argType",
))
# Etiqueta de un archivo de valores -> tipo de recurso de su name="".
ETIQUETA_TIPO = {
    "string": "string", "color": "color", "dimen": "dimen",
    "style": "style", "integer": "integer", "bool": "bool",
    "plurals": "plurals", "string-array": "array", "integer-array": "array",
    "array": "array", "attr": "attr", "declare-styleable": "styleable",
    "drawable": "drawable", "fraction": "fraction",
}


def tiene_alnum(texto: str) -> bool:
    return any(char.isalnum() for char in texto)


def recurso(tipo: str, nombre: str, sink) -> str:
    """Nombre de recurso ofuscado si corresponde (misma decision que
    R.<tipo>.<nombre>: datos.se_ofusca)."""
    if not datos.se_ofusca(tipo, nombre):
        return nombre
    if "." in nombre and tipo != "style":
        return nombre
    return sink.recurso(tipo, nombre)


def tecnico(cuerpo: str) -> bool:
    """Valor tecnico que se deja: numeros, dimensiones, colores, ratios y
    palabras de valores.txt unidas por | , o - (center_vertical|start)."""
    texto = cuerpo.strip()
    if NUM_RE.match(texto) or COLOR_RE.match(texto) or RATIO_RE.match(texto):
        return True
    palabras = datos.valores()
    partes = [parte.strip() for parte in re.split(r"[|,]", texto)]
    if not any(partes):
        return False
    for parte in partes:
        if not parte or NUM_RE.match(parte) or COLOR_RE.match(parte):
            continue
        if not all(palabra in palabras for palabra in parte.split("-")):
            return False
    return True


def ruta_clase(valor: str, sink) -> str:
    """Clase con paquete (com.x.ui.Vista, .carrito.CarritoActivity): igual
    que un import de Kotlin. El primer segmento permitido queda, los del
    medio son pkg y la clase (ultimo o junto a $) es IDENT normal."""
    relativo = valor.startswith(".")
    ruta = valor[1:] if relativo else valor
    if not relativo and sink.keeps_package(ruta):
        return valor
    partes = re.split(r"([.$])", ruta)
    nombres, separadores = partes[0::2], partes[1::2]
    salida = []
    for indice, nombre in enumerate(nombres):
        es_clase = (
            indice == len(nombres) - 1
            or separadores[indice] == "$"
            or (indice > 0 and separadores[indice - 1] == "$")
        )
        if es_clase:
            salida.append(sink.ident(nombre, "Cls"))
        elif indice == 0 and not relativo and nombre in sink.primeros:
            salida.append(nombre)
        else:
            salida.append(sink.paquete(nombre))
        if indice < len(separadores):
            salida.append(separadores[indice])
    return ("." if relativo else "") + "".join(salida)


def _ruta_paquete(ruta: str, sink) -> str:
    """Paquete de una referencia @com.x:tipo/nombre."""
    if sink.keeps_package(ruta + ".R"):
        return ruta
    partes = ruta.split(".")
    salida = []
    for indice, nombre in enumerate(partes):
        if indice == 0 and nombre in sink.primeros:
            salida.append(nombre)
        else:
            salida.append(sink.paquete(nombre))
    return ".".join(salida)


def referencia(cuerpo: str, sink):
    """@[+][paquete:]tipo/nombre y ?[paquete:][attr/]nombre; None si no lo es."""
    encontrado = REF_RE.match(cuerpo)
    if encontrado is not None:
        mas, estrella, paquete, tipo, nombre = encontrado.groups()
        if tipo not in recursos.TIPOS:
            return None
        if paquete == "android":
            return cuerpo
        prefijo = _ruta_paquete(paquete, sink) + ":" if paquete else ""
        return "@%s%s%s%s/%s" % (mas, estrella, prefijo, tipo, recurso(tipo, nombre, sink))
    encontrado = ATTR_REF_RE.match(cuerpo)
    if encontrado is None:
        return None
    estrella, paquete, attr, nombre = encontrado.groups()
    if paquete == "android":
        return cuerpo
    prefijo = _ruta_paquete(paquete, sink) + ":" if paquete else ""
    return "?%s%s%s%s" % (estrella, prefijo, attr or "", recurso("attr", nombre, sink))


def nombre_atributo(nombre: str, sink) -> str:
    """Nombre de un atributo: android: y tools: quedan; un app: (o de otro
    namespace) desconocido se ofusca como recurso attr."""
    espacio, _, local = nombre.rpartition(":")
    if not IDENT_RE.match(local):
        return nombre
    if espacio == "xmlns":
        return nombre if local in NS_CONOCIDOS else "xmlns:" + sink.paquete(local)
    if espacio in NS_FRAMEWORK:
        return nombre
    if not espacio:
        if local in datos.atributos() or recursos.es_nuevo(local):
            return nombre
        return sink.ident(local, "prop")
    if not IDENT_RE.match(espacio):
        return nombre
    salida_espacio = espacio if espacio in NS_CONOCIDOS else sink.paquete(espacio)
    if local.startswith("layout_"):
        return salida_espacio + ":" + local
    return salida_espacio + ":" + recurso("attr", local, sink)


def nombre_etiqueta(nombre: str, sink) -> str:
    """Etiqueta: sin punto es del framework (TextView, include, merge);
    con punto es una clase (androidx.x.Vista o com.x.ui.VistaPropia)."""
    if "." not in nombre or not CLASE_RE.match(nombre):
        return nombre
    return ruta_clase(nombre, sink)


def _nombre_en_valores(cuerpo, etiqueta, padre, atributos, sink):
    """name="..." de un archivo de valores (<string name>, <item type>)."""
    if etiqueta == "item":
        tipo = atributos.get("type")
        if tipo in recursos.TIPOS and recursos.es_nombre(cuerpo):
            return recurso(tipo, cuerpo, sink)
        if padre == "style":
            return nombre_atributo(cuerpo, sink) if ":" in cuerpo else recurso("attr", cuerpo, sink)
        return None
    tipo = ETIQUETA_TIPO.get(etiqueta)
    if tipo is None or not recursos.es_nombre(cuerpo):
        return None
    if tipo == "attr" and ":" in cuerpo:
        return cuerpo
    return recurso(tipo, cuerpo, sink)


def _especial(cuerpo, atributo, etiqueta, padre, atributos, sink):
    """Valores que dependen del atributo; None si no aplica."""
    if atributo.startswith("xmlns:") or atributo == "xmlns":
        return cuerpo if cuerpo in URLS_NS else sink.string(cuerpo)
    if atributo in ATRIBUTOS_CLASE and CLASE_RE.match(cuerpo):
        return ruta_clase(cuerpo, sink)
    if atributo == "android:onClick" and IDENT_RE.match(cuerpo):
        return sink.ident(cuerpo, "fn")
    if atributo == "name":
        return _nombre_en_valores(cuerpo, etiqueta, padre, atributos, sink)
    if atributo == "parent" and etiqueta == "style" and recursos.es_nombre(cuerpo):
        return recurso("style", cuerpo, sink)
    return None


def valor(cuerpo, atributo, etiqueta, padre, atributos, sink) -> str:
    """Valor de un atributo (atributo con namespace) o texto entre
    etiquetas (atributo None), ya ofuscado y sin comillas."""
    if not tiene_alnum(cuerpo):
        return cuerpo
    hecho = sink.plugin_valor(atributo, cuerpo)
    if hecho is not None:
        return hecho
    if atributo is not None:
        hecho = _especial(cuerpo, atributo, etiqueta, padre, atributos, sink)
        if hecho is not None:
            return hecho
    if cuerpo in ("@null", "@empty"):
        return cuerpo
    if cuerpo[:1] in "@?":
        hecho = referencia(cuerpo, sink)
        if hecho is not None:
            return hecho
    if tecnico(cuerpo):
        return cuerpo
    return sink.string(cuerpo)
