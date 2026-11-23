"""Ajustes editables desde la pagina (06, seccion 3; 10, seccion 3).

Valida y guarda en CODEVEIL_HOME/config.json SOLO las claves que la
pagina puede cambiar (providers, default_model, timeout,
chat_archive_after_days, chat_delete_after_archived_days) y las listas personales terminos.txt y
usuario.txt. Todo lo demas de config.json (workspace_root, ai_root,
port, view_access, claves desconocidas) se conserva tal cual: la
pagina no puede mover carpetas ni cambiar el puerto. Al guardar solo
se escriben claves en ingles y se quitan las equivalentes antiguas en
espanol (config.LEGACY_KEYS). La API de la pagina sigue usando los
nombres en espanol (proveedores, nombre, tipo, modelos...), que
config.normalize_config traduce. Escrituras atomicas con permisos
0o600 cuando el sistema lo permite.

La API key NUNCA pasa por aqui: vive en api_key_<nombre>.txt y la
maneja ajustes_key.py. Ningun mensaje de error cita valores recibidos.
"""

from __future__ import annotations

import json
import os
import threading

from .chats import atomic_write_text
from .config import (
    DEFAULT_ARCHIVE_DAYS,
    DEFAULT_DELETE_DAYS,
    DEFAULT_REASONING_DISPLAY,
    DEFAULT_REASONING_EFFORT,
    MAX_DAYS,
    REASONING_DISPLAY,
    REASONING_EFFORT,
    normalize_config,
)
from .proveedor import NOMBRE_RE, TIPOS, ProviderError, _base_url

EDITABLES = (
    "providers",
    "default_model",
    "timeout",
    "chat_archive_after_days",
    "chat_delete_after_archived_days",
)
# Nombres de la API de la pagina (espanol) -> claves de config.json.
CAMPOS_PAGINA = {
    "archivar_dias": "chat_archive_after_days",
    "borrar_archivados_dias": "chat_delete_after_archived_days",
}
MAX_PROVEEDORES = 20
MAX_MODELOS = 50
MAX_TEXTO = 200
MAX_LINEAS = 1000
MAX_URL = 500
CANDADO = threading.Lock()


class SettingsError(Exception):
    """Ajuste invalido o imposible de guardar; codigo HTTP y mensaje."""

    def __init__(self, mensaje: str, codigo: int = 400):
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje


def _texto(valor, campo: str, obligatorio: bool = True, largo: int = MAX_TEXTO) -> str:
    """Texto de una linea, sin caracteres de control y con tope."""
    if valor is None:
        valor = ""
    if not isinstance(valor, str):
        raise SettingsError("%s: debe ser texto" % campo)
    valor = valor.strip()
    if obligatorio and not valor:
        raise SettingsError("%s: no puede quedar vacio" % campo)
    if len(valor) > largo or any(ord(ch) < 32 or ord(ch) == 127 for ch in valor):
        raise SettingsError("%s: texto invalido o demasiado largo" % campo)
    return valor


def _numero(valor, campo: str, minimo: float, maximo: float, entero: bool):
    """Numero en [minimo, maximo]; None si viene vacio."""
    if valor is None or valor == "":
        return None
    if isinstance(valor, bool):
        raise SettingsError("%s: debe ser un numero" % campo)
    try:
        numero = int(valor) if entero else float(valor)
    except (TypeError, ValueError):
        raise SettingsError("%s: debe ser un numero" % campo) from None
    if entero and isinstance(valor, float) and valor != int(valor):
        raise SettingsError("%s: debe ser un numero entero" % campo)
    if not minimo <= numero <= maximo:
        raise SettingsError("%s: fuera de rango (%g a %g)" % (campo, minimo, maximo))
    if not entero and numero == int(numero):
        numero = int(numero)
    return numero


def _modelos(valor, etiqueta: str) -> list:
    if not isinstance(valor, list) or not valor:
        raise SettingsError("%s: agrega al menos un modelo" % etiqueta)
    if len(valor) > MAX_MODELOS:
        raise SettingsError("%s: demasiados modelos" % etiqueta)
    modelos, vistos = [], set()
    for item in valor:
        if not isinstance(item, dict):
            raise SettingsError("%s: modelo invalido" % etiqueta)
        ident = _texto(item.get("id"), etiqueta + ", id del modelo")
        if ident in vistos:
            raise SettingsError("%s: id de modelo repetido" % etiqueta)
        vistos.add(ident)
        nombre = _texto(item.get("name"), etiqueta + ", nombre visible", False)
        mostrar = item.get("reasoning_display", DEFAULT_REASONING_DISPLAY)
        if mostrar not in REASONING_DISPLAY:
            raise SettingsError(
                "%s: razonamiento (mostrar) invalido (no, final o vivo)" % etiqueta)
        pedir = item.get("reasoning_effort", DEFAULT_REASONING_EFFORT)
        if pedir not in REASONING_EFFORT:
            raise SettingsError(
                "%s: razonamiento (pedir) invalido (defecto, bajo, medio o alto)"
                % etiqueta)
        modelos.append({
            "id": ident,
            "name": nombre or ident,
            "reasoning_display": mostrar,
            "reasoning_effort": pedir,
        })
    return modelos


def _proveedor(item, indice: int) -> dict:
    etiqueta = "proveedor %d" % (indice + 1)
    if not isinstance(item, dict):
        raise SettingsError("%s: formato invalido" % etiqueta)
    nombre = item.get("name")
    if not isinstance(nombre, str) or not NOMBRE_RE.match(nombre.strip()):
        raise SettingsError("%s: nombre invalido (letras, digitos, - o _)" % etiqueta)
    nombre = nombre.strip()
    etiqueta = "proveedor " + nombre
    tipo = str(item.get("type") or "").strip().lower()
    if tipo not in TIPOS:
        raise SettingsError("%s: tipo invalido (openai o anthropic)" % etiqueta)
    url = _texto(item.get("baseURL"), etiqueta + ", baseURL", True, MAX_URL)
    try:
        url = _base_url(url)
    except ProviderError as error:
        raise SettingsError("%s: %s" % (etiqueta, error)) from None
    if tipo == "anthropic" and url.lower().endswith("/v1"):
        raise SettingsError(
            "%s: en anthropic la baseURL es solo el host (sin /v1)" % etiqueta
        )
    limpio = {"name": nombre, "type": tipo, "baseURL": url}
    limpio["models"] = _modelos(item.get("models"), etiqueta)
    max_tokens = _numero(item.get("max_tokens"), etiqueta + ", max_tokens", 1, 1000000, True)
    if max_tokens is not None:
        limpio["max_tokens"] = max_tokens
    timeout = _numero(item.get("timeout"), etiqueta + ", timeout", 1, 3600, False)
    if timeout is not None:
        limpio["timeout"] = timeout
    return limpio


def _proveedores(valor) -> list:
    if valor is None:
        return []
    if not isinstance(valor, list) or len(valor) > MAX_PROVEEDORES:
        raise SettingsError("proveedores: lista invalida")
    lista, vistos = [], set()
    for indice, item in enumerate(valor):
        limpio = _proveedor(item, indice)
        # Sin distinguir mayusculas: el archivo de key y la variable de
        # entorno chocarian (Windows no distingue en nombres de archivo).
        clave = limpio["name"].lower()
        if clave in vistos:
            raise SettingsError("proveedores: nombre repetido")
        vistos.add(clave)
        lista.append(limpio)
    return lista


def _defecto(valor, proveedores: list):
    if not valor or not proveedores:
        return None
    if not isinstance(valor, dict):
        raise SettingsError("modelo por defecto invalido")
    nombre = str(valor.get("provider") or "")
    modelo = str(valor.get("model") or "")
    for item in proveedores:
        if item["name"] == nombre:
            if any(m["id"] == modelo for m in item["models"]):
                return {"provider": nombre, "model": modelo}
    raise SettingsError("el modelo por defecto no esta entre los configurados")


def _lineas(valor, campo: str) -> list:
    """Lista de terminos: lista de textos o texto con una linea por termino."""
    if valor is None:
        return []
    if isinstance(valor, str):
        valor = valor.split("\n")
    if not isinstance(valor, list) or len(valor) > MAX_LINEAS:
        raise SettingsError("%s: lista invalida" % campo)
    lineas = []
    for item in valor:
        texto = _texto(item, campo, False)
        if texto and not texto.startswith("#") and texto not in lineas:
            lineas.append(texto)
    return lineas


def _renombrar(datos: dict, tabla: dict) -> dict:
    """Copia con los nombres de la pagina pasados a las claves de
    config.json (si vienen ambos gana la clave de config.json)."""
    out = {k: v for k, v in datos.items() if k not in tabla}
    for viejo, nuevo in tabla.items():
        if viejo in datos and nuevo not in out:
            out[nuevo] = datos[viejo]
    return out


def validar(datos: dict) -> dict:
    """Ajustes limpios (claves en ingles) a partir del JSON de la pagina,
    que usa los nombres en espanol; SettingsError si no es valido."""
    if not isinstance(datos, dict):
        raise SettingsError("ajustes invalidos")
    terminos, usuario = datos.get("terminos"), datos.get("usuario")
    datos = normalize_config(_renombrar(datos, CAMPOS_PAGINA))
    proveedores = _proveedores(datos.get("providers"))
    timeout = _numero(datos.get("timeout"), "timeout global", 1, 3600, False)
    archivar = _numero(
        datos.get("chat_archive_after_days"), "dias para archivar", 1, MAX_DAYS, True
    )
    borrar = _numero(
        datos.get("chat_delete_after_archived_days"),
        "dias para borrar archivados", 1, MAX_DAYS, True,
    )
    return {
        "providers": proveedores,
        "default_model": _defecto(datos.get("default_model"), proveedores),
        "timeout": timeout if timeout is not None else 120,
        "chat_archive_after_days": archivar if archivar is not None else DEFAULT_ARCHIVE_DAYS,
        "chat_delete_after_archived_days": borrar if borrar is not None else DEFAULT_DELETE_DAYS,
        "terminos": _lineas(terminos, "terminos sensibles"),
        "usuario": _lineas(usuario, "nombres personales"),
    }


def leer_config_crudo(home) -> dict:
    """config.json tal cual esta en disco ({} si no existe).

    Si existe pero esta mal formado se rechaza el guardado: sobrescribirlo
    perderia lo que el humano escribio a mano.
    """
    ruta = os.path.join(str(home), "config.json")
    if not os.path.isfile(ruta):
        return {}
    try:
        with open(ruta, "r", encoding="utf-8") as handle:
            datos = json.load(handle)
    except (OSError, ValueError):
        datos = None
    if not isinstance(datos, dict):
        raise SettingsError(
            "config.json esta mal formado: corrigelo a mano antes de guardar", 409
        )
    return datos


def _guardar_lista(home, nombre: str, lineas: list, actuales: list) -> None:
    """Reescribe terminos.txt o usuario.txt solo si la lista cambio
    (asi se conservan los comentarios de un archivo editado a mano)."""
    if lineas == actuales:
        return
    texto = "".join(linea + "\n" for linea in lineas)
    atomic_write_text(os.path.join(str(home), nombre), texto, restricted=True)


def guardar(app, datos: dict) -> None:
    """Valida, escribe config.json y las listas, y recarga app.config.

    La recarga reemplaza el dict (no lo muta): un envio en curso sigue
    con la configuracion con la que empezo.
    """
    limpio = validar(datos)
    with CANDADO:
        # Migra las claves antiguas (espanol) y deja las desconocidas.
        crudo = normalize_config(leer_config_crudo(app.home))
        for clave in EDITABLES:
            crudo[clave] = limpio[clave]
        texto = json.dumps(crudo, ensure_ascii=True, indent=2) + "\n"
        atomic_write_text(os.path.join(app.home, "config.json"), texto, restricted=True)
        _guardar_lista(app.home, "terminos.txt", limpio["terminos"], app.terminos_precargados())
        _guardar_lista(app.home, "usuario.txt", limpio["usuario"], app.usuario_nombres())
        nueva = dict(app.config)
        for clave in EDITABLES:
            nueva[clave] = limpio[clave]
        app.config = nueva
