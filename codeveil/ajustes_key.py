"""API keys, vista y endpoints de /api/ajustes (06, seccion 3).

La pagina solo ESCRIBE la key: el servidor nunca la devuelve, ni
entera ni en parte. El estado que informa es uno de "archivo",
"entorno" o "sin_configurar" (y el nombre de la variable de entorno
que se consultaria, que no es secreto). La key se guarda en
CODEVEIL_HOME/api_key_<nombre>.txt con escritura atomica y 0o600, y
nunca en config.json. "Probar conexion" hace una llamada minima con la
config guardada y devuelve ok o el error generico de proveedor.py.
"""

from __future__ import annotations

import json
import os
import re

from . import ajustes
from .ajustes import SettingsError
from .chats import atomic_write_text
from .config import model_for_page
from .proveedor import (
    leer_entorno_key,
    NOMBRE_RE,
    ProviderError,
    _post,
    armar_peticion,
    leer_api_key,
    resolver,
)

MAX_KEY = 4096
# Caracteres invisibles que se cuelan al copiar desde documentos o chats.
INVISIBLES = frozenset("\u200b\u200c\u200d\u2060\ufeff\u00a0\u00ad")
ARCHIVO_RE = re.compile(r"^api_key_([A-Za-z0-9_-]{1,64})\.txt$")
PROBAR_TIMEOUT = 30
PROBAR_MAX_TOKENS = 16


def variable_entorno(nombre: str) -> str:
    """Variable de entorno que proveedor.leer_api_key consulta."""
    return "CODEVEIL_API_KEY_" + re.sub(r"[^A-Z0-9]", "_", nombre.upper())


def _ruta_key(home, nombre: str) -> str:
    if not NOMBRE_RE.match(nombre or ""):
        raise SettingsError("nombre de proveedor invalido")
    return os.path.join(str(home), "api_key_%s.txt" % nombre)


def _archivo_con_key(ruta: str) -> bool:
    """True si el archivo existe y tiene algo (no se devuelve el contenido)."""
    try:
        with open(ruta, "r", encoding="utf-8") as handle:
            return bool(handle.read(MAX_KEY + 1).strip())
    except (OSError, UnicodeDecodeError):
        return False


def estado_key(home, nombre: str) -> dict:
    """{estado, variable}: de donde saldria la key, mismo orden que leer_api_key."""
    variable = variable_entorno(nombre)
    if _archivo_con_key(_ruta_key(home, nombre)):
        estado = "archivo"
    elif leer_entorno_key(nombre):
        estado = "entorno"
    else:
        estado = "sin_configurar"
    return {"estado": estado, "variable": variable}


def keys_huerfanas(home, nombres) -> list:
    """Archivos api_key_<x>.txt de proveedores que ya no estan configurados."""
    usados = {n.lower() for n in nombres}
    try:
        entradas = sorted(os.listdir(str(home)))
    except OSError:
        return []
    huerfanas = []
    for entrada in entradas:
        coincide = ARCHIVO_RE.match(entrada)
        if coincide and coincide.group(1).lower() not in usados:
            huerfanas.append(coincide.group(1))
    return huerfanas


def vista(app) -> dict:
    """Ajustes editables para la pagina: sin keys ni rutas internas.

    Las claves internas son en ingles (config.json); la pagina conserva
    los nombres en espanol (proveedores, nombre, tipo, modelos...).
    """
    config = app.config
    proveedores = []
    for item in config.get("providers") or []:
        if not isinstance(item, dict):
            continue
        nombre = str(item.get("name") or "")
        modelos = []
        for modelo in item.get("models") or []:
            if modelo:
                modelos.append(model_for_page(modelo))
        datos = {
            "nombre": nombre,
            "tipo": str(item.get("type") or "openai"),
            "baseURL": str(item.get("baseURL") or ""),
            "modelos": modelos,
            "max_tokens": item.get("max_tokens") if _es_numero(item.get("max_tokens")) else None,
            "timeout": item.get("timeout") if _es_numero(item.get("timeout")) else None,
        }
        if NOMBRE_RE.match(nombre):
            datos["key"] = estado_key(app.home, nombre)
        else:
            datos["key"] = {"estado": "sin_configurar", "variable": ""}
        proveedores.append(datos)
    return {
        "proveedores": proveedores,
        "modelo_por_defecto": _defecto_pagina(config.get("default_model")),
        "api_timeout": config.get("timeout"),
        "archivar_dias": config.get("chat_archive_after_days"),
        "borrar_archivados_dias": config.get("chat_delete_after_archived_days"),
        "terminos": app.terminos_precargados(),
        "usuario": app.usuario_nombres(),
        "keys_huerfanas": keys_huerfanas(app.home, [p["nombre"] for p in proveedores]),
    }


def _defecto_pagina(valor):
    """default_model interno -> {proveedor, modelo} de la pagina."""
    if not isinstance(valor, dict):
        return None
    return {"proveedor": valor.get("provider"), "modelo": valor.get("model")}


def _es_numero(valor) -> bool:
    return isinstance(valor, (int, float)) and not isinstance(valor, bool)


def _configurado(app, nombre: str) -> bool:
    return any(
        isinstance(p, dict) and str(p.get("name") or "") == nombre
        for p in app.config.get("providers") or []
    )


def limpiar_key(key: str) -> str:
    """Quita lo que se cuela al copiar una key: espacios en los extremos,
    saltos de linea y tabuladores (tambien internos, de una key partida en
    varias lineas), caracteres invisibles (espacio de ancho cero, BOM,
    espacio no separable) y un prefijo "Bearer " pegado por error. Un
    espacio normal en medio NO se quita (suele indicar que se pego algo de
    mas): guardar_key lo rechaza con su posicion.
    """
    key = "".join(ch for ch in key if ch not in INVISIBLES).strip()
    partes = key.split(None, 1)
    if len(partes) == 2 and partes[0].lower() == "bearer":
        key = partes[1]
    return "".join(ch for ch in key if ch not in "\r\n\t\v\f")


def guardar_key(app, datos: dict) -> dict:
    """Escribe api_key_<nombre>.txt (solo proveedores ya guardados)."""
    nombre = str(datos.get("proveedor") or "")
    ruta = _ruta_key(app.home, nombre)
    if not _configurado(app, nombre):
        raise SettingsError("guarda el proveedor antes de configurar su key")
    key = datos.get("key")
    if not isinstance(key, str):
        raise SettingsError("API key invalida")
    key = limpiar_key(key)
    # Los mensajes nunca citan la key recibida ni partes de ella.
    if not key:
        raise SettingsError("API key vacia")
    if len(key) > MAX_KEY:
        raise SettingsError("API key demasiado larga (maximo %d caracteres)" % MAX_KEY)
    for posicion, ch in enumerate(key, start=1):
        if ch == " ":
            raise SettingsError(
                "API key con un espacio en la posicion %d de %d: parece que se "
                "pego algo de mas" % (posicion, len(key))
            )
        if ord(ch) < 33 or ord(ch) > 126:
            raise SettingsError(
                "API key con un caracter no valido en la posicion %d de %d "
                "(solo se admiten caracteres ASCII visibles; revisa que no se "
                "haya copiado un caracter especial)" % (posicion, len(key))
            )
    with ajustes.CANDADO:
        atomic_write_text(ruta, key + "\n", restricted=True)
    return {"ok": True, "key": estado_key(app.home, nombre)}


def borrar_key(app, nombre: str) -> dict:
    """Borra api_key_<nombre>.txt. Una key de variable de entorno no se toca."""
    ruta = _ruta_key(app.home, nombre)
    with ajustes.CANDADO:
        if not os.path.isfile(ruta):
            if estado_key(app.home, nombre)["estado"] == "entorno":
                raise SettingsError(
                    "la key viene de la variable de entorno %s: quitala del"
                    " sistema" % variable_entorno(nombre), 409
                )
            raise SettingsError("no hay key guardada para ese proveedor", 404)
        os.remove(ruta)
    return {"ok": True, "key": estado_key(app.home, nombre)}


def probar(app, datos: dict) -> dict:
    """Llamada minima ("ping") al proveedor y modelo guardados.

    Devuelve {ok: true, mensaje} o {ok: false, error} con el texto
    generico de proveedor.py (codigo HTTP como mucho; nunca la key ni el
    cuerpo de la respuesta).
    """
    nombre = str(datos.get("proveedor") or "")
    modelo = str(datos.get("modelo") or "") or None
    if not _configurado(app, nombre):
        return {"ok": False, "error": "guarda el proveedor antes de probarlo"}
    try:
        destino = resolver(app.config, nombre, modelo)
        destino.timeout = min(destino.timeout, PROBAR_TIMEOUT)
        destino.max_tokens = PROBAR_MAX_TOKENS
        key = leer_api_key(app.home, nombre)
        url, headers, cuerpo = armar_peticion(
            destino, key, "Responde solo: ok", [{"role": "user", "content": "ping"}]
        )
        if destino.tipo == "openai" and destino.razonamiento_pedir == "default":
            # Los modelos de razonamiento de openai rechazan max_tokens:
            # con "Razonamiento: pedir" distinto de defecto no se manda (y
            # el ping manda reasoning_effort, asi se prueba que lo acepta).
            datos_cuerpo = json.loads(cuerpo.decode("utf-8"))
            datos_cuerpo["max_tokens"] = PROBAR_MAX_TOKENS
            cuerpo = json.dumps(datos_cuerpo).encode("utf-8")
        _post(destino, url, headers, cuerpo, con_motivo=True)
    except ProviderError as error:
        return {"ok": False, "error": str(error)}
    return {"ok": True, "mensaje": "conexion correcta con %s / %s" % (nombre, destino.modelo)}


# ----------------------------------------------------------------------
# Despacho HTTP (server.py ya valido Host, token y limite de cuerpo)
# ----------------------------------------------------------------------


def atender_post(app, ruta: str, datos: dict):
    """(codigo, json) para POST /api/ajustes, /key y /probar."""
    try:
        if ruta == "/api/ajustes":
            ajustes.guardar(app, datos)
            return 200, {"ok": True, "ajustes": vista(app)}
        if ruta == "/api/ajustes/key":
            return 200, guardar_key(app, datos)
        if ruta == "/api/ajustes/probar":
            return 200, probar(app, datos)
    except SettingsError as error:
        return error.codigo, {"error": error.mensaje}
    except OSError:
        return 500, {"error": "no se pudo escribir en CODEVEIL_HOME"}
    return 404, {"error": "ruta no encontrada"}


def atender_delete(app, ruta: str):
    """(codigo, json) para DELETE /api/ajustes/key/<nombre>."""
    prefijo = "/api/ajustes/key/"
    if not ruta.startswith(prefijo):
        return 404, {"error": "ruta no encontrada"}
    try:
        return 200, borrar_key(app, ruta[len(prefijo):])
    except SettingsError as error:
        return error.codigo, {"error": error.mensaje}
    except OSError:
        return 500, {"error": "no se pudo borrar el archivo de la key"}
