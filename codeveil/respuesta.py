"""Respuesta libre del modelo en modo API (etapa 7).

La respuesta se guarda OFUSCADA en el turno y se sirve RESTAURADA. No
hay formato estricto: se parte en segmentos de texto y bloques de
codigo cercados con ``` (o ~~~). El texto se restaura con
restore_prose y cada bloque con restore_code, con el lexer del lenguaje
del bloque (etiqueta ```swift / ```kotlin o extension del nombre de
archivo alias; Kotlin por defecto). Los NEW_ quedan tal cual
y se listan como pendientes de renombrar.
"""

from __future__ import annotations

import re

from . import lenguajes
from .report import NEW_WORD_RE
from .restore import restore_code, restore_filename, restore_prose

FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
# Linea que solo dice "Archivo: X" (con negritas o backticks opcionales).
ARCHIVO_RE = re.compile(
    r"^\s*(?:\*\*)?archivo\s*:\s*(?:\*\*)?\s*`?([^`\s*]+)`?\s*(?:\*\*)?\s*:?\s*$",
    re.IGNORECASE,
)
NOMBRE_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*\.[A-Za-z0-9]+$")
# Item de lista markdown (- , * , + o 1. / 1)) y titulo (# a ######).
ITEM_LISTA_RE = re.compile(r"^\s*(?:[-*+]|\d{1,9}[.)])\s+(.*)$")
TITULO_RE = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$")
# Pedidos sin "?" (conservador: solo al inicio de la frase). Acepta las
# vocales con tilde que suele escribir el modelo (\u00e1 = a con tilde).
_A = "(?:a|\u00e1)"
_E = "(?:e|\u00e9)"
_I = "(?:i|\u00ed)"
PEDIDO_RE = re.compile(
    r"^(?:por\s+favor,?\s+)?(?:"
    r"si\s+me\s+(?:pasas|compartes|mandas|env" + _I + r"as|muestras)\b"
    r"|(?:p" + _A + r"same|p" + _A + r"samel[oa]s?|compart" + _E + r"me"
    r"|compart" + _I + r"me|m" + _A + r"ndame|env" + _I + r"ame|env" + _I + r"a"
    r"|mu" + _E + r"strame)\b"
    r"|necesito\s+(?:ver|revisar|saber|conocer|el|la|los|las|un|una"
    r"|que\s+me\s+(?:pases|compartas|mandes|env" + _I + r"es|muestres))\b"
    r")",
    re.IGNORECASE,
)


def partir(texto: str) -> list:
    """Segmentos {tipo: texto|codigo, ...} del texto, sin restaurar.

    Un bloque de codigo lleva lang, nombre (alias de archivo tomado del
    info string o de una linea "Archivo: X" justo antes) y code. Un
    bloque sin cierre llega hasta el final.
    """
    lineas = (texto or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    segmentos = []
    prosa = []
    indice = 0
    while indice < len(lineas):
        abre = FENCE_RE.match(lineas[indice])
        if abre is None:
            prosa.append(lineas[indice])
            indice += 1
            continue
        marca = abre.group(1)
        info = abre.group(2).strip().split()
        lang = info[0] if info else ""
        nombre = _nombre_archivo(info, prosa)
        codigo = []
        indice += 1
        while indice < len(lineas):
            linea = lineas[indice].strip()
            if linea.startswith(marca[0] * len(marca)) and not linea.strip(marca[0]):
                indice += 1
                break
            codigo.append(lineas[indice])
            indice += 1
        _agregar_prosa(segmentos, prosa)
        prosa = []
        segmentos.append(
            {"tipo": "codigo", "lang": lang, "nombre": nombre, "code": "\n".join(codigo)}
        )
    _agregar_prosa(segmentos, prosa)
    return segmentos


def _nombre_archivo(info: list, prosa: list) -> str:
    """Alias de archivo del info string o de la linea previa Archivo: X.

    Si sale de la linea "Archivo: X", esa linea se quita de la prosa
    (la pagina ya muestra el nombre en la cabecera del bloque).
    """
    for palabra in info[1:] if info else []:
        palabra = palabra.strip("`\"'")
        if palabra.lower().startswith(("title=", "file=", "archivo=")):
            palabra = palabra.split("=", 1)[1].strip("`\"'")
        if NOMBRE_RE.match(palabra):
            return palabra
    if info and NOMBRE_RE.match(info[0]):
        return info[0]
    for indice in range(len(prosa) - 1, -1, -1):
        if not prosa[indice].strip():
            continue
        encontrado = ARCHIVO_RE.match(prosa[indice])
        if encontrado is None:
            return ""
        del prosa[indice:]
        return encontrado.group(1).rstrip(":")
    return ""


def _agregar_prosa(segmentos: list, prosa: list) -> None:
    """Agrega un segmento de texto si tiene contenido."""
    texto = "\n".join(prosa).strip("\n")
    if texto.strip():
        segmentos.append({"tipo": "texto", "text": texto})


def lenguaje_de_bloque(lang: str, nombre: str):
    """Lenguaje de un bloque cercado: etiqueta (```swift), luego la
    extension del nombre de archivo alias y por defecto Kotlin."""
    por_etiqueta = lenguajes.por_etiqueta(lang)
    if por_etiqueta is not None:
        return por_etiqueta
    if lenguajes.extension(nombre):
        por_nombre = lenguajes.por_nombre_archivo(nombre)
        if por_nombre is not None:
            return por_nombre
    return lenguajes.defecto()


def _avisos_de(restaurado, avisos: list, donde: str = "") -> None:
    """Agrega los avisos de un RestoreResult como textos cortos.

    Solo texto ofuscado o generico: alias desconocidos (tal cual los
    escribio el modelo), nombres compuestos con su sugerencia (la pagina
    ya muestra nombres reales) y advertencias de restore_code.
    """
    prefijo = (donde + ": ") if donde else ""
    textos = ["alias desconocido: " + alias for alias in restaurado.unknown_aliases]
    for item in restaurado.suspicious:
        textos.append("nombre compuesto: %s (quizas %s)" % (
            item.get("token", ""), item.get("suggestion", "")))
    textos.extend(restaurado.warnings)
    for texto in textos:
        if prefijo + texto not in avisos:
            avisos.append(prefijo + texto)


def restaurar(texto: str, mapping) -> dict:
    """Respuesta restaurada: segmentos, texto completo, NEW_ vistos y
    avisos de restauracion (alias desconocidos, compuestos, warnings)."""
    segmentos = []
    nuevos = {}
    avisos = []
    for segmento in partir(texto):
        if segmento["tipo"] == "texto":
            restaurado = restore_prose(segmento["text"], mapping)
            segmentos.append({"tipo": "texto", "text": restaurado.text})
            _sumar(nuevos, restaurado.new_names)
            _avisos_de(restaurado, avisos)
            continue
        lenguaje = lenguaje_de_bloque(segmento["lang"], segmento["nombre"])
        restaurado = restore_code(segmento["code"], mapping, lenguaje)
        _sumar(nuevos, restaurado.new_names)
        nombre = segmento["nombre"]
        if nombre:
            avisos_nombre = []
            real = restore_filename(nombre, mapping, avisos_nombre)
            nombre = real if real else restore_prose(nombre, mapping).text
            for aviso in avisos_nombre:
                if aviso not in avisos:
                    avisos.append(aviso)
        _avisos_de(restaurado, avisos, nombre or "bloque de codigo")
        segmentos.append(
            {
                "tipo": "codigo",
                "lang": segmento["lang"],
                "nombre": nombre,
                "code": restaurado.text,
            }
        )
    partes = []
    for segmento in segmentos:
        if segmento["tipo"] == "texto":
            partes.append(segmento["text"])
        else:
            partes.append("```%s\n%s\n```" % (segmento["lang"], segmento["code"]))
    return {
        "segmentos": segmentos,
        "text": "\n\n".join(partes),
        "new_names": nuevos,
        "avisos": avisos,
    }


def _sumar(destino: dict, origen: dict) -> None:
    """Suma conteos de NEW_."""
    for nombre, cuenta in (origen or {}).items():
        destino[nombre] = destino.get(nombre, 0) + cuenta


def pedidos(segmentos: list) -> list:
    """Preguntas o pedidos de una respuesta ya restaurada (chats api).

    Recorre solo los segmentos de texto: cada item de lista (- , * , 1.)
    con sus lineas de continuacion, cada titulo y cada parrafo es un
    candidato; queda si termina en "?" (ignorando negritas, backticks y
    parentesis de cierre) o si es un pedido tipico sin "?" (es_pedido).
    Sin duplicados, en orden de aparicion.
    """
    encontrados = []
    for segmento in segmentos or []:
        if segmento.get("tipo") != "texto":
            continue
        for item in _items_de_texto(segmento.get("text") or ""):
            limpio = " ".join(item.replace("**", "").split())
            if limpio.rstrip("*_`) ").endswith("?") or es_pedido(limpio):
                _agregar_una_vez(encontrados, limpio)
    return encontrados


def es_pedido(frase: str) -> bool:
    """True si la frase empieza como un pedido tipico sin "?": "Si me
    pasas...", "Pasame/Comparteme/Mandame/Enviame/Envia...", "Necesito
    ver/el/que me pases...". Ignora signos de apertura y enfasis."""
    inicio = (frase or "").lstrip(" \t*_`(\"'\u00bf\u00a1>")
    return PEDIDO_RE.match(inicio) is not None


def _items_de_texto(texto: str) -> list:
    """Items de lista, titulos y parrafos de un texto markdown."""
    items = []
    actual = None
    en_lista = False
    for linea in texto.split("\n"):
        if not linea.strip():
            actual = None
            continue
        item = ITEM_LISTA_RE.match(linea)
        titulo = TITULO_RE.match(linea)
        if item or titulo:
            actual = [(item or titulo).group(1)]
            items.append(actual)
            en_lista = bool(item)
            actual = actual if item else None
        elif actual is not None and (not en_lista or linea[:1].isspace()):
            actual.append(linea.strip())
        else:
            actual = [linea.strip()]
            items.append(actual)
            en_lista = False
    return [" ".join(partes) for partes in items]


def _agregar_una_vez(lista: list, valor) -> None:
    if valor not in lista:
        lista.append(valor)


def mencion(numeros: list) -> str:
    """'mencionado en la respuesta 2' o 'en las respuestas 1, 2 y 4'."""
    if len(numeros) == 1:
        return "mencionado en la respuesta %d" % numeros[0]
    textos = [str(n) for n in numeros]
    return "mencionado en las respuestas %s y %s" % (", ".join(textos[:-1]), textos[-1])


def nuevos_en_respuestas(chat, base=None) -> dict:
    """NEW_ pendientes de un chat api: nombre -> [donde aparece].

    base: los de los bloques del humano (new_names_pending), ya con
    nombres reales de archivo. Un bloque de la IA con nombre suma su
    archivo (alias restaurado al nombre real). Si un NEW_ no aparece en
    ningun archivo (solo en el texto o en bloques sin nombre), su unico
    lugar es "mencionado en la respuesta N" (N cuenta las respuestas del
    chat desde 1). Sin duplicados; excluye los marcados como renombrados.
    """
    archivos = {nombre: list(lugares) for nombre, lugares in (base or {}).items()}
    orden = list(archivos)
    menciones = {}
    numero = 0
    for turno in chat.turns:
        if turno.role != "respuesta":
            continue
        numero += 1
        for segmento in partir(turno.text):
            archivo = None
            fuente = segmento.get("text") or segmento.get("code") or ""
            if segmento["tipo"] == "codigo" and segmento["nombre"]:
                archivo = (restore_filename(segmento["nombre"], chat.mapping)
                           or restore_prose(segmento["nombre"], chat.mapping).text)
            for nombre in NEW_WORD_RE.findall(fuente):
                if nombre == "NEW_" or nombre in chat.resolved_new:
                    continue
                _agregar_una_vez(orden, nombre)
                if archivo:
                    _agregar_una_vez(archivos.setdefault(nombre, []), archivo)
                else:
                    _agregar_una_vez(menciones.setdefault(nombre, []), numero)
    pendientes = {}
    for nombre in orden:
        if archivos.get(nombre):
            pendientes[nombre] = archivos[nombre]
        else:
            pendientes[nombre] = [mencion(menciones[nombre])]
    return pendientes
