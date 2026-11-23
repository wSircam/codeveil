"""Definiciones por lenguaje (etapa 9).

Cada lenguaje soportado es una instancia de Lenguaje con todo lo que
antes estaba fijo para Kotlin: extensiones de archivo, lexer propio,
clasificacion de simbolos, sentencias de ruta (package/import), listas
base de la allowlist (data/base/<datos>/) y la sintaxis de comentarios
e interpolacion. No hay parser generico: cada lenguaje trae su lexer.

El lenguaje se elige POR BLOQUE segun la extension del nombre de
archivo. Un nombre sin extension es Kotlin (04 D.6). Una extension
desconocida no tiene lenguaje: el bloque se rechaza, nunca se ofusca
a ciegas.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

DEFECTO = "kotlin"


@dataclass(frozen=True)
class Language:
    """Todo lo especifico de un lenguaje de programacion."""

    id: str
    # Extensiones con punto, en minusculas; la primera es la principal.
    extensiones: tuple
    # Etiquetas de bloque cercado (```swift) que indican este lenguaje.
    etiquetas: tuple
    # Lexer sin perdida y clasificacion de simbolos (04 A y 04 C).
    tokenize: Callable
    scan_symbols: Callable
    # Subcarpeta de data/base y listas (categoria, archivo) en orden.
    datos: str
    listas: tuple
    # Archivo de prefijos de paquete permitidos (None si no aplica).
    prefijos_paquete: str
    # Keywords que abren una sentencia de ruta al inicio de linea.
    sentencias_ruta: tuple
    # Primer segmento de ruta que se deja sin ofuscar (04 D.5).
    primeros_segmentos: frozenset
    # True: un import cuyo primer segmento esta en la allowlist queda igual.
    import_por_allowlist: bool
    # Keywords que pueden ir entre import y la ruta (import struct X.Y).
    import_tipos: frozenset
    # Comentario de linea y de bloque (para el marcador //@ia).
    comentario_linea: str
    comentario_bloque: tuple
    # Interpolacion dentro del cuerpo de un string (se cuenta en el reporte).
    interpolacion: "re.Pattern"
    # Etapa 11 (04_I). True: aplican las reglas de Android (R.<tipo>.<nombre>
    # y los plugins de acceso a vistas en Kotlin; recursos en XML).
    android: bool = False
    # Ganchos opcionales de un lenguaje que no sigue el recorrido generico
    # por token (XML). None: el comportamiento de Kotlin y Swift.
    # ofuscar_bloque(tokens, ctx) -> texto; ofuscar_nombre(nombre, tokens,
    # ctx) -> nombre; restaurar_bloque(texto, mapping) -> RestoreResult;
    # nombres_fuga(tokens, allowlist) -> [nombre]; recursos(tokens,
    # nombre) -> [(tipo, nombre)] para el escaneo previo del envio.
    ofuscar_bloque: Callable = None
    ofuscar_nombre: Callable = None
    restaurar_bloque: Callable = None
    nombres_fuga: Callable = None
    recursos: Callable = None


_REGISTRO = {}


def registrar(lenguaje: Language) -> None:
    """Agrega un lenguaje al registro (orden de registro estable)."""
    _REGISTRO[lenguaje.id] = lenguaje


def todos() -> list:
    """Lenguajes registrados en orden estable."""
    return list(_REGISTRO.values())


def por_id(identificador: str):
    """Lenguaje por id, o None."""
    return _REGISTRO.get((identificador or "").strip().lower())


def defecto() -> Language:
    """Lenguaje por defecto (Kotlin)."""
    return _REGISTRO[DEFECTO]


def extension(nombre: str) -> str:
    """Extension en minusculas con punto, o "" si no tiene (04 D.6)."""
    nombre = (nombre or "").strip()
    indice = nombre.rfind(".")
    if indice <= 0:
        return ""
    return nombre[indice:].lower()


def por_nombre_archivo(nombre: str):
    """Lenguaje de un nombre de archivo; sin extension es Kotlin.

    Devuelve None si la extension no es de ningun lenguaje soportado.
    """
    ext = extension(nombre)
    if not ext:
        return defecto()
    for lenguaje in _REGISTRO.values():
        if ext in lenguaje.extensiones:
            return lenguaje
    return None


def para_archivo(nombre: str) -> Language:
    """Lenguaje de un nombre de archivo; Kotlin si no se reconoce.

    Solo para leer codigo ya aceptado (restaurar); para aceptar un
    bloque nuevo se usa por_nombre_archivo y se rechaza el None.
    """
    return por_nombre_archivo(nombre) or defecto()


def ids_de_archivos(nombres) -> list:
    """Ids de lenguaje de los nombres dados, sin repetir, en orden."""
    ids = []
    for nombre in nombres:
        lenguaje = por_nombre_archivo(nombre)
        if lenguaje is not None and lenguaje.id not in ids:
            ids.append(lenguaje.id)
    return ids


def por_etiqueta(etiqueta: str):
    """Lenguaje de la etiqueta de un bloque cercado (```swift), o None."""
    etiqueta = (etiqueta or "").strip().lower()
    if not etiqueta:
        return None
    for lenguaje in _REGISTRO.values():
        if etiqueta in lenguaje.etiquetas:
            return lenguaje
    return None


def extensiones_soportadas() -> list:
    """Todas las extensiones soportadas, en orden de registro."""
    return [ext for lenguaje in _REGISTRO.values() for ext in lenguaje.extensiones]


def mensaje_no_soportada(nombre: str) -> str:
    """Error claro para un archivo de extension desconocida (sin el nombre)."""
    return "extension no soportada: %s (soportadas: %s)" % (
        extension(nombre) or "(ninguna)",
        ", ".join(extensiones_soportadas()),
    )


def cuerpo_string(literal: str) -> str:
    """Cuerpo de un STRING sin delimitadores: comillas simples o triples y
    las almohadillas de un raw string de Swift."""
    hashes = len(literal) - len(literal.lstrip("#"))
    if hashes and literal.endswith("#" * hashes) and len(literal) >= 2 * hashes + 2:
        literal = literal[hashes:-hashes]
    if literal.startswith('"""') and literal.endswith('"""') and len(literal) >= 6:
        return literal[3:-3]
    if literal.startswith('"') and literal.endswith('"') and len(literal) >= 2:
        return literal[1:-1]
    return literal


def para_config() -> list:
    """Lista para /api/config: [{id, extensiones}]."""
    return [
        {"id": lenguaje.id, "extensiones": list(lenguaje.extensiones)}
        for lenguaje in _REGISTRO.values()
    ]


def _cargar() -> None:
    """Registra los lenguajes incluidos (Kotlin primero)."""
    from . import groovy, java, kotlin, swift, xml

    registrar(kotlin.KOTLIN)
    registrar(java.JAVA)
    registrar(groovy.GROOVY)
    registrar(swift.SWIFT)
    registrar(xml.XML)


_cargar()
