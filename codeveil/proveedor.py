"""Cliente de proveedores de modelos para el modo API (etapa 7).

Dos tipos de proveedor, ambos con urllib.request de la libreria
estandar:

- "openai" (por defecto, compatible): POST {baseURL}/chat/completions
  con Authorization: Bearer KEY y cuerpo {model, messages}.
- "anthropic": POST {baseURL}/v1/messages con x-api-key y
  anthropic-version, cuerpo {model, max_tokens, system, messages}.

La API key se lee de CODEVEIL_HOME/api_key_<proveedor>.txt o de la
variable de entorno CODEVEIL_API_KEY_<PROVEEDOR>. Nunca se guarda en
config.json, nunca se registra y nunca aparece en un mensaje de error:
toda excepcion de urllib se traduce a ProveedorError con un texto
generico (codigo HTTP como mucho), sin URL, headers ni cuerpo, y sin
encadenar la excepcion original.
"""

from __future__ import annotations

import json
import os
import re
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlparse

from .config import model_reasoning

DEFAULT_TIMEOUT = 120
DEFAULT_MAX_TOKENS = 4096
ANTHROPIC_VERSION = "2023-06-01"
TIPOS = ("openai", "anthropic")
MAX_RESPONSE_BYTES = 20 * 1024 * 1024
NOMBRE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
LOOPBACK = ("127.0.0.1", "localhost", "::1")

SIN_PROVEEDORES = (
    "no hay proveedores configurados: agrega uno en la lista providers"
    " de CODEVEIL_HOME/config.json"
)


class ProveedorError(Exception):
    """Error al resolver o llamar a un proveedor.

    El mensaje nunca incluye la API key, la URL completa, headers, el
    texto enviado ni el cuerpo de la respuesta.
    """


@dataclass
class Destino:
    """Proveedor y modelo resueltos, listos para llamar."""

    nombre: str
    tipo: str
    base_url: str
    modelo: str
    timeout: float
    max_tokens: int
    # Razonamiento del modelo (config.REASONING_DISPLAY / REASONING_EFFORT).
    razonamiento_mostrar: str = "final"
    razonamiento_pedir: str = "default"


# Pedido de razonamiento: openai-compatibles -> reasoning_effort;
# anthropic -> thinking con estos budget_tokens.
EFFORT_OPENAI = {"low": "low", "medium": "medium", "high": "high"}
BUDGET_ANTHROPIC = {"low": 1024, "medium": 4096, "high": 16384}
SUGERENCIA_EFFORT = (
    "; si el modelo no acepta el pedido de razonamiento, pon"
    " \"Razonamiento: pedir\" en defecto (Ajustes > Proveedores y modelos)"
)


def _modelo_id(modelo) -> str:
    """Id de un modelo de la lista: dict con id o texto simple."""
    if isinstance(modelo, dict):
        return str(modelo.get("id") or "")
    return str(modelo or "")


def _timeout(config: dict, proveedor: dict) -> float:
    """Timeout del proveedor, o timeout global, o 120 s."""
    for valor in (proveedor.get("timeout"), config.get("timeout")):
        try:
            numero = float(valor)
        except (TypeError, ValueError):
            continue
        if numero > 0:
            return numero
    return float(DEFAULT_TIMEOUT)


def _base_url(valor) -> str:
    """Valida baseURL: https, o http solo hacia la propia maquina."""
    texto = str(valor or "").strip().rstrip("/")
    partes = urlparse(texto)
    if partes.scheme not in ("http", "https") or not partes.hostname:
        raise ProveedorError("baseURL del proveedor invalida")
    if partes.query or partes.fragment or partes.username or partes.password:
        raise ProveedorError("baseURL del proveedor invalida")
    if partes.scheme == "http" and partes.hostname not in LOOPBACK:
        raise ProveedorError(
            "baseURL del proveedor debe usar https (http solo para 127.0.0.1)"
        )
    return texto


def resolver(config: dict, proveedor: str = None, modelo: str = None) -> Destino:
    """Busca proveedor y modelo en la configuracion.

    Sin proveedor elegido usa default_model, y si no hay, el
    primer modelo del primer proveedor. ProveedorError si no hay
    proveedores o el elegido no existe.
    """
    config = config or {}
    lista = [p for p in (config.get("providers") or []) if isinstance(p, dict)]
    if not lista:
        raise ProveedorError(SIN_PROVEEDORES)
    if not proveedor:
        defecto = config.get("default_model") or {}
        if isinstance(defecto, dict) and defecto.get("provider"):
            proveedor = str(defecto.get("provider"))
            modelo = modelo or str(defecto.get("model") or "")
        else:
            proveedor = str(lista[0].get("name") or "")
    elegido = None
    for item in lista:
        if str(item.get("name") or "") == proveedor:
            elegido = item
            break
    if elegido is None:
        raise ProveedorError("el proveedor elegido no esta configurado")
    modelos = elegido.get("models") or []
    ids = [_modelo_id(m) for m in modelos]
    ids = [i for i in ids if i]
    if not modelo:
        if not ids:
            raise ProveedorError("el proveedor no tiene modelos configurados")
        modelo = ids[0]
    elif ids and modelo not in ids:
        raise ProveedorError("el modelo elegido no esta configurado")
    tipo = str(elegido.get("type") or "openai").lower()
    if tipo not in TIPOS:
        raise ProveedorError("tipo de proveedor invalido (openai o anthropic)")
    try:
        max_tokens = int(elegido.get("max_tokens") or DEFAULT_MAX_TOKENS)
    except (TypeError, ValueError):
        max_tokens = DEFAULT_MAX_TOKENS
    entrada = next((m for m in modelos if isinstance(m, dict)
                    and _modelo_id(m) == str(modelo)), None)
    mostrar, pedir = model_reasoning(entrada)
    return Destino(
        nombre=proveedor,
        tipo=tipo,
        base_url=_base_url(elegido.get("baseURL")),
        modelo=str(modelo),
        timeout=_timeout(config, elegido),
        max_tokens=max(1, max_tokens),
        razonamiento_mostrar=mostrar,
        razonamiento_pedir=pedir,
    )


# Prefijo antiguo de la variable de la API key (legado, aun se acepta).
LEGACY_API_KEY_PREFIX = "OFUSCADOR_API_KEY_"


def _sufijo_variable(nombre: str) -> str:
    return re.sub(r"[^A-Z0-9]", "_", nombre.upper())


def leer_entorno_key(nombre: str) -> str:
    """Valor de CODEVEIL_API_KEY_<NOMBRE>, o del legado OFUSCADOR_API_KEY_."""
    sufijo = _sufijo_variable(nombre)
    for prefijo in ("CODEVEIL_API_KEY_", LEGACY_API_KEY_PREFIX):
        valor = (os.environ.get(prefijo + sufijo) or "").strip()
        if valor:
            return valor
    return ""


def leer_api_key(home, nombre: str) -> str:
    """API key de CODEVEIL_HOME/api_key_<nombre>.txt o del entorno.

    Primero el archivo, despues CODEVEIL_API_KEY_<NOMBRE> (mayusculas,
    con todo lo que no sea letra o digito cambiado por _).
    """
    if not NOMBRE_RE.match(nombre or ""):
        raise ProveedorError(
            "nombre de proveedor invalido para la API key (usa letras,"
            " digitos, - o _)"
        )
    ruta = os.path.join(str(home), "api_key_%s.txt" % nombre)
    try:
        with open(ruta, "r", encoding="utf-8") as handle:
            key = handle.read().strip()
    except OSError:
        key = ""
    if not key:
        key = leer_entorno_key(nombre)
    if not key:
        raise ProveedorError(
            "falta la API key del proveedor: crea CODEVEIL_HOME/api_key_"
            "<proveedor>.txt o la variable CODEVEIL_API_KEY_<PROVEEDOR>"
        )
    if any(ord(ch) < 33 or ord(ch) > 126 for ch in key):
        raise ProveedorError("la API key tiene caracteres invalidos")
    return key


def armar_peticion(destino: Destino, key: str, sistema: str, mensajes: list,
                   stream: bool = False):
    """(url, headers, cuerpo JSON) segun el tipo de proveedor.

    Con "Razonamiento: pedir" (destino.razonamiento_pedir) distinto de
    default: openai manda reasoning_effort; anthropic manda thinking con
    budget_tokens y, si max_tokens no supera el budget, lo sube a budget +
    max_tokens (asi la respuesta conserva su margen). stream=True pide la
    respuesta por SSE (proveedor_stream.py).
    """
    headers = {"Content-Type": "application/json",
               "Accept": "text/event-stream" if stream else "application/json"}
    pedir = destino.razonamiento_pedir
    if destino.tipo == "anthropic":
        url = destino.base_url + "/v1/messages"
        headers["x-api-key"] = key
        headers["anthropic-version"] = ANTHROPIC_VERSION
        cuerpo = {
            "model": destino.modelo,
            "max_tokens": destino.max_tokens,
            "system": sistema,
            "messages": list(mensajes),
        }
        if pedir in BUDGET_ANTHROPIC:
            budget = BUDGET_ANTHROPIC[pedir]
            cuerpo["thinking"] = {"type": "enabled", "budget_tokens": budget}
            if cuerpo["max_tokens"] <= budget:
                cuerpo["max_tokens"] = budget + destino.max_tokens
        if stream:
            cuerpo["stream"] = True
    else:
        url = destino.base_url + "/chat/completions"
        headers["Authorization"] = "Bearer " + key
        cuerpo = {
            "model": destino.modelo,
            "messages": [{"role": "system", "content": sistema}] + list(mensajes),
        }
        if pedir in EFFORT_OPENAI:
            cuerpo["reasoning_effort"] = EFFORT_OPENAI[pedir]
        if stream:
            cuerpo["stream"] = True
            cuerpo["stream_options"] = {"include_usage": True}
    return url, headers, json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")


class _SinRedireccion(urllib.request.HTTPRedirectHandler):
    """No sigue redirecciones: la API key no viaja a otro destino."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _abridor(url: str):
    """Opener sin redirecciones; sin proxy hacia la propia maquina."""
    handlers = [_SinRedireccion()]
    if urlparse(url).hostname in LOOPBACK:
        handlers.append(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*handlers)


def _mensaje_http(codigo: int) -> str:
    """Texto generico para un codigo HTTP del proveedor."""
    if codigo in (401, 403):
        detalle = "credenciales rechazadas (revisa la API key)"
    elif codigo == 404:
        detalle = "ruta o modelo no encontrados (revisa baseURL y modelo)"
    elif codigo == 429:
        detalle = "limite de uso alcanzado"
    elif 300 <= codigo < 400:
        detalle = "redireccion no permitida"
    elif codigo >= 500:
        detalle = "error interno del proveedor"
    else:
        detalle = "peticion rechazada"
    return "error del proveedor: HTTP %d, %s" % (codigo, detalle)


MAX_MOTIVO = 200


def _secretos(headers: dict) -> list:
    """Valores de los headers con la key, para borrarlos de un mensaje."""
    valores = []
    for nombre, valor in (headers or {}).items():
        if nombre.lower() in ("authorization", "x-api-key") and valor:
            valores.append(str(valor))
            if str(valor).lower().startswith("bearer "):
                valores.append(str(valor)[7:])
    return [v for v in valores if len(v) >= 4]


def motivo_del_proveedor(fallo, secretos: list) -> str:
    """Texto corto del error que explica el proveedor (por ejemplo "model
    not found"), sacado SOLO de los campos de mensaje del JSON de error.
    Sin la key (se borra si el proveedor la repitiera), en ASCII visible,
    una linea y como mucho MAX_MOTIVO caracteres. "" si no hay nada util.
    """
    try:
        datos = json.loads(fallo.read(8192).decode("utf-8", "replace"))
    except Exception:
        return ""
    texto = ""
    if isinstance(datos, dict):
        error = datos.get("error")
        if isinstance(error, dict):
            texto = error.get("message") or error.get("type") or ""
        elif isinstance(error, str):
            texto = error
        texto = texto or datos.get("message") or datos.get("detail") or ""
    if not isinstance(texto, str):
        texto = json.dumps(texto)[:MAX_MOTIVO]
    for secreto in secretos:
        texto = texto.replace(secreto, "[key]")
    texto = "".join(ch if 32 <= ord(ch) < 127 else " " for ch in texto)
    texto = " ".join(texto.split())
    if len(texto) > MAX_MOTIVO:
        texto = texto[:MAX_MOTIVO - 3] + "..."
    return texto


def _post(destino: Destino, url: str, headers: dict, cuerpo: bytes,
          con_motivo: bool = False) -> bytes:
    """POST sanitizado: toda falla sale como ProveedorError generico.

    con_motivo=True agrega el motivo corto del proveedor (motivo_del_proveedor).
    Solo lo usa "Probar conexion", que manda un "ping" fijo: en un envio
    del chat el error del proveedor podria repetir texto de la conversacion,
    asi que ahi el mensaje sigue siendo generico.
    """
    respuesta = abrir(destino, url, headers, cuerpo, con_motivo)
    try:
        with respuesta:
            return respuesta.read(MAX_RESPONSE_BYTES + 1)
    except (socket.timeout, TimeoutError):
        error = "tiempo de espera agotado (%g s)" % destino.timeout
    except Exception:
        error = "error de red al llamar al proveedor"
    raise ProveedorError(error)


def abrir(destino: Destino, url: str, headers: dict, cuerpo: bytes,
          con_motivo: bool = False):
    """Abre el POST y devuelve la respuesta HTTP sin leer el cuerpo.

    Toda falla sale como ProveedorError generico (ver _post). Un 400 con
    un pedido de razonamiento sugiere ponerlo en defecto.
    """
    peticion = urllib.request.Request(url, data=cuerpo, headers=headers, method="POST")
    error = None
    try:
        return _abridor(url).open(peticion, timeout=destino.timeout)
    except urllib.error.HTTPError as fallo:
        codigo = int(getattr(fallo, "code", 0) or 0)
        motivo = motivo_del_proveedor(fallo, _secretos(headers)) if con_motivo else ""
        try:
            fallo.close()
        except Exception:
            pass
        error = _mensaje_http(codigo)
        if motivo:
            error += " (el proveedor dice: %s)" % motivo
        if codigo == 400 and destino.razonamiento_pedir != "default":
            error += SUGERENCIA_EFFORT
    except urllib.error.URLError as fallo:
        if isinstance(getattr(fallo, "reason", None), (socket.timeout, TimeoutError)):
            error = "tiempo de espera agotado (%g s)" % destino.timeout
        else:
            error = "error de red al llamar al proveedor"
    except (socket.timeout, TimeoutError):
        error = "tiempo de espera agotado (%g s)" % destino.timeout
    except Exception:
        error = "error de red al llamar al proveedor"
    raise ProveedorError(error)


def _texto_respuesta(tipo: str, datos) -> str:
    """Texto del modelo segun el formato del proveedor."""
    if tipo == "anthropic":
        partes = datos.get("content") or []
        return "".join(
            str(p.get("text") or "")
            for p in partes
            if isinstance(p, dict) and p.get("type") == "text"
        )
    opciones = datos.get("choices") or []
    if not opciones or not isinstance(opciones[0], dict):
        return ""
    contenido = (opciones[0].get("message") or {}).get("content")
    if isinstance(contenido, list):
        return "".join(
            str(p.get("text") or "") for p in contenido if isinstance(p, dict)
        )
    return str(contenido or "")


_THINK = re.compile(r"\A\s*<think>(.*?)</think>\s*", re.DOTALL)


def _separar_think(texto: str):
    """Separa un <think>...</think> al INICIO del texto: (texto, razonamiento)."""
    m = _THINK.match(texto)
    if not m:
        return texto, None
    return texto[m.end():], m.group(1).strip() or None


def _razonamiento(tipo: str, datos):
    """Razonamiento que el proveedor devuelve aparte, o None (tolerante)."""
    if tipo == "anthropic":
        partes = datos.get("content") or []
        piezas = [
            str(p.get("thinking") or "")
            for p in partes
            if isinstance(p, dict) and p.get("type") == "thinking"
        ]
        return "\n\n".join(x for x in piezas if x.strip()) or None
    opciones = datos.get("choices") or []
    if not opciones or not isinstance(opciones[0], dict):
        return None
    mensaje = opciones[0].get("message")
    if not isinstance(mensaje, dict):
        return None
    for clave in ("reasoning_content", "reasoning"):
        valor = mensaje.get(clave)
        if isinstance(valor, str) and valor.strip():
            return valor
    return None


def _entero(valor):
    """Entero no negativo, o None (bool, texto, decimales y negativos no valen)."""
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:
        return None
    return valor


def extraer_uso(tipo: str, datos):
    """Tokens de la respuesta: {"entrada": int, "salida": int} o None.

    Tolerante: si falta usage o un contador no es un entero no negativo,
    devuelve None (nunca un 0 falso). En anthropic la entrada suma los
    tokens de cache (cache_creation_input_tokens y cache_read_input_tokens)
    cuando vienen como enteros validos.
    """
    uso = datos.get("usage") if isinstance(datos, dict) else None
    if not isinstance(uso, dict):
        return None
    if tipo == "anthropic":
        entrada = _entero(uso.get("input_tokens"))
        salida = _entero(uso.get("output_tokens"))
        if entrada is not None:
            for clave in ("cache_creation_input_tokens", "cache_read_input_tokens"):
                extra = _entero(uso.get(clave))
                if extra is not None:
                    entrada += extra
    else:
        entrada = _entero(uso.get("prompt_tokens"))
        salida = _entero(uso.get("completion_tokens"))
    if entrada is None or salida is None:
        return None
    return {"entrada": entrada, "salida": salida}


def llamar_completo(destino: Destino, key: str, sistema: str, mensajes: list):
    """Envia la conversacion y devuelve (texto, uso, razonamiento).

    uso es {"entrada": int, "salida": int} o None si el proveedor no lo dio.
    razonamiento es un string o None (reasoning_content / reasoning, un
    <think> al inicio del texto o bloques thinking de anthropic); se
    pide solo si el modelo tiene "Razonamiento: pedir" distinto de
    default. mensajes es la lista de turnos {role: user|assistant,
    content}. Sin reintentos ni streaming (el streaming esta en
    proveedor_stream.llamar_en_vivo).
    ProveedorError ante cualquier falla.
    """
    url, headers, cuerpo = armar_peticion(destino, key, sistema, mensajes)
    return procesar_json(destino, _post(destino, url, headers, cuerpo))


def procesar_json(destino: Destino, bruto: bytes):
    """(texto, uso, razonamiento) de una respuesta JSON completa."""
    if len(bruto) > MAX_RESPONSE_BYTES:
        raise ProveedorError("respuesta del proveedor demasiado grande")
    try:
        datos = json.loads(bruto.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise ProveedorError("respuesta del proveedor no valida") from None
    if not isinstance(datos, dict):
        raise ProveedorError("respuesta del proveedor no valida")
    texto = _texto_respuesta(destino.tipo, datos)
    razon = _razonamiento(destino.tipo, datos)
    texto, think = _separar_think(texto)
    if think:
        razon = think if not razon else razon + "\n\n" + think
    if not texto.strip():
        raise ProveedorError("respuesta vacia del proveedor")
    return texto, extraer_uso(destino.tipo, datos), razon


def llamar_con_uso(destino: Destino, key: str, sistema: str, mensajes: list):
    """Como llamar_completo, pero devuelve (texto, uso)."""
    texto, uso, _ = llamar_completo(destino, key, sistema, mensajes)
    return texto, uso


def llamar(destino: Destino, key: str, sistema: str, mensajes: list) -> str:
    """Como llamar_con_uso, pero devuelve solo el texto del modelo."""
    return llamar_con_uso(destino, key, sistema, mensajes)[0]
