"""Respuesta del modelo en vivo (streaming SSE), solo libreria estandar.

Se usa cuando el modelo tiene "Razonamiento: mostrar" en vivo
(reasoning_display = "live"). Misma peticion que proveedor.py con
stream=True, mismos topes (MAX_RESPONSE_BYTES), timeouts (por lectura),
sin redirecciones y los mismos mensajes genericos de error: nunca la
key, la URL ni el cuerpo.

- openai: lineas `data: {...}` con choices[0].delta.content y
  reasoning_content / reasoning; `data: [DONE]` al final; el uso llega
  en el ultimo trozo gracias a stream_options.include_usage.
- anthropic: eventos message_start (uso de entrada), content_block_start
  y content_block_delta (text_delta / thinking_delta), message_delta (uso
  de salida), message_stop y error.

El resultado final (texto, uso, razonamiento) es el mismo que daria
proveedor.llamar_completo con la respuesta completa: un <think> inicial
se separa con la misma regla. Mientras llega, al_delta(tipo, texto)
recibe cada pedazo nuevo, tipo "texto" o "razonamiento" (texto OFUSCADO:
la restauracion la hace envivo.py).
"""

from __future__ import annotations

import json
import socket

from .proveedor import (
    MAX_RESPONSE_BYTES,
    ProveedorError,
    _separar_think,
    abrir,
    armar_peticion,
    extraer_uso,
    procesar_json,
)

MAX_LINEA = 1024 * 1024
MSG_ERROR_MITAD = "el proveedor corto la respuesta con un error"
MSG_INVALIDA = "respuesta del proveedor no valida"
MSG_CORTADA = "la respuesta del proveedor se corto antes de terminar"


class LectorSSE:
    """Parser SSE incremental: se le dan bytes partidos en cualquier
    punto y devuelve los eventos completos como (evento, datos)."""

    def __init__(self):
        self._resto = b""
        self._evento = ""
        self._datos = []

    def alimentar(self, trozo: bytes) -> list:
        self._resto += trozo
        eventos = []
        while True:
            corte = self._resto.find(b"\n")
            if corte < 0:
                break
            linea = self._resto[:corte]
            self._resto = self._resto[corte + 1:]
            self._linea(linea, eventos)
        if len(self._resto) > MAX_LINEA:
            raise ProveedorError(MSG_INVALIDA)
        return eventos

    def terminar(self) -> list:
        """Fin del flujo. Como dice la especificacion SSE, un evento sin
        su linea en blanco final esta incompleto y se descarta (el
        llamador nota que falto [DONE] / message_stop)."""
        self._resto = b""
        self._evento = ""
        self._datos = []
        return []

    def _linea(self, linea: bytes, eventos: list) -> None:
        if linea.endswith(b"\r"):
            linea = linea[:-1]
        texto = linea.decode("utf-8", "replace")
        if not texto:
            self._despachar(eventos)
            return
        if texto.startswith(":"):
            return
        campo, _, valor = texto.partition(":")
        if valor.startswith(" "):
            valor = valor[1:]
        if campo == "data":
            self._datos.append(valor)
        elif campo == "event":
            self._evento = valor

    def _despachar(self, eventos: list) -> None:
        if self._datos:
            eventos.append((self._evento, "\n".join(self._datos)))
        self._evento = ""
        self._datos = []


class _Contenido:
    """Texto que llega en pedazos, con un posible <think> al inicio que
    se manda como razonamiento. `crudo` guarda todo tal cual llego."""

    ABRE, CIERRA = "<think>", "</think>"

    def __init__(self, al_delta):
        self.al_delta = al_delta
        self.crudo = []
        self._estado = "inicio"
        self._pendiente = ""

    def agregar(self, pedazo: str) -> None:
        if not pedazo:
            return
        self.crudo.append(pedazo)
        self._seguir(pedazo)

    def _seguir(self, pedazo: str) -> None:
        if self._estado == "texto":
            self.al_delta("texto", pedazo)
            return
        self._pendiente += pedazo
        visible = self._pendiente.lstrip()
        if self._estado == "inicio":
            if not visible or (self.ABRE.startswith(visible) and visible != self.ABRE):
                return
            if visible.startswith(self.ABRE):
                self._estado, self._pendiente = "think", ""
                self._seguir(visible[len(self.ABRE):])
            else:
                self._estado, todo, self._pendiente = "texto", self._pendiente, ""
                self.al_delta("texto", todo)
        elif self._estado == "think":
            fin = self._pendiente.find(self.CIERRA)
            if fin >= 0:
                antes, resto = self._pendiente[:fin], self._pendiente[fin + len(self.CIERRA):]
                self._estado, self._pendiente = "despues", ""
                if antes:
                    self.al_delta("razonamiento", antes)
                self._seguir(resto)
                return
            # Se guarda la cola por si "</think>" llega partido.
            seguro = len(self._pendiente) - (len(self.CIERRA) - 1)
            if seguro > 0:
                self.al_delta("razonamiento", self._pendiente[:seguro])
                self._pendiente = self._pendiente[seguro:]
        elif visible:  # "despues": se saltan los blancos tras </think>
            self._estado, self._pendiente = "texto", ""
            self.al_delta("texto", visible)


def _json(datos: str):
    try:
        valor = json.loads(datos)
    except ValueError:
        raise ProveedorError(MSG_INVALIDA) from None
    if not isinstance(valor, dict):
        raise ProveedorError(MSG_INVALIDA)
    return valor


class _EstadoOpenAI:
    def __init__(self, al_delta):
        self.al_delta = al_delta
        self.contenido = _Contenido(al_delta)
        self.razon = []
        self.uso = None
        self.terminado = False

    def evento(self, _nombre: str, datos: str) -> None:
        if datos.strip() == "[DONE]":
            self.terminado = True
            return
        obj = _json(datos)
        if obj.get("error"):
            raise ProveedorError(MSG_ERROR_MITAD)
        if isinstance(obj.get("usage"), dict):
            self.uso = extraer_uso("openai", obj) or self.uso
        opciones = obj.get("choices") or []
        if not opciones or not isinstance(opciones[0], dict):
            return
        delta = opciones[0].get("delta") or {}
        if not isinstance(delta, dict):
            return
        for clave in ("reasoning_content", "reasoning"):
            valor = delta.get(clave)
            if isinstance(valor, str) and valor:
                self.razon.append(valor)
                self.al_delta("razonamiento", valor)
                break
        valor = delta.get("content")
        if isinstance(valor, str):
            self.contenido.agregar(valor)

    def resultado(self):
        razon = "".join(self.razon)
        return "".join(self.contenido.crudo), self.uso, razon if razon.strip() else None


class _EstadoAnthropic:
    def __init__(self, al_delta):
        self.al_delta = al_delta
        self.contenido = _Contenido(al_delta)
        self.bloques = {}
        self.uso = {}
        self.terminado = False

    def evento(self, _nombre: str, datos: str) -> None:
        obj = _json(datos)
        tipo = obj.get("type")
        if tipo == "error":
            raise ProveedorError(MSG_ERROR_MITAD)
        if tipo == "message_start":
            mensaje = obj.get("message") or {}
            if isinstance(mensaje, dict) and isinstance(mensaje.get("usage"), dict):
                self.uso.update(mensaje["usage"])
        elif tipo == "message_delta":
            if isinstance(obj.get("usage"), dict):
                self.uso.update(obj["usage"])
        elif tipo == "message_stop":
            self.terminado = True
        elif tipo == "content_block_start":
            bloque = obj.get("content_block") or {}
            if isinstance(bloque, dict) and bloque.get("type") == "thinking":
                if any(b.strip() for b in self.bloques.values()):
                    self.al_delta("razonamiento", "\n\n")
                self.bloques[obj.get("index")] = ""
        elif tipo == "content_block_delta":
            self._delta(obj)

    def _delta(self, obj: dict) -> None:
        delta = obj.get("delta") or {}
        if not isinstance(delta, dict):
            return
        if delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
            self.contenido.agregar(delta["text"])
        elif delta.get("type") == "thinking_delta" and isinstance(delta.get("thinking"), str):
            indice = obj.get("index")
            self.bloques[indice] = self.bloques.get(indice, "") + delta["thinking"]
            self.al_delta("razonamiento", delta["thinking"])

    def resultado(self):
        razon = "\n\n".join(b for b in self.bloques.values() if b.strip())
        uso = extraer_uso("anthropic", {"usage": self.uso}) if self.uso else None
        return "".join(self.contenido.crudo), uso, razon or None


def estado_para(tipo: str, al_delta):
    """Acumulador de eventos SSE del proveedor `tipo`."""
    if tipo == "anthropic":
        return _EstadoAnthropic(al_delta)
    return _EstadoOpenAI(al_delta)


def cerrar_resultado(estado):
    """(texto, uso, razonamiento) final, con la regla del <think> inicial."""
    texto, uso, razon = estado.resultado()
    texto, think = _separar_think(texto)
    if think:
        razon = think if not razon else razon + "\n\n" + think
    if not texto.strip():
        raise ProveedorError("respuesta vacia del proveedor")
    return texto, uso, razon


def _leer(destino, respuesta, estado) -> None:
    """Lee el flujo linea a linea hasta [DONE] / message_stop o el fin."""
    lector = LectorSSE()
    total = 0
    while not estado.terminado:
        linea = respuesta.readline(MAX_LINEA + 1)
        if not linea:
            break
        total += len(linea)
        if total > MAX_RESPONSE_BYTES:
            raise ProveedorError("respuesta del proveedor demasiado grande")
        for nombre, datos in lector.alimentar(linea):
            estado.evento(nombre, datos)
            if estado.terminado:
                return
    for nombre, datos in lector.terminar():
        if not estado.terminado:
            estado.evento(nombre, datos)
    if not estado.terminado:
        # Sin [DONE] / message_stop la respuesta pudo quedar a medias: no
        # se guarda un turno incompleto.
        raise ProveedorError(MSG_CORTADA)


def llamar_en_vivo(destino, key: str, sistema: str, mensajes: list, al_delta):
    """Como proveedor.llamar_completo, pero con stream=True y al_delta.

    Si el proveedor ignora stream y contesta un JSON comun, se procesa
    igual (y al_delta recibe el texto y el razonamiento completos).
    ProveedorError ante cualquier falla, tambien a mitad del flujo.
    """
    url, headers, cuerpo = armar_peticion(destino, key, sistema, mensajes, stream=True)
    respuesta = abrir(destino, url, headers, cuerpo)
    error = None
    try:
        with respuesta:
            tipo = str(respuesta.headers.get("Content-Type") or "").lower()
            if "text/event-stream" not in tipo:
                texto, uso, razon = procesar_json(
                    destino, respuesta.read(MAX_RESPONSE_BYTES + 1))
                if razon:
                    al_delta("razonamiento", razon)
                al_delta("texto", texto)
                return texto, uso, razon
            estado = estado_para(destino.tipo, al_delta)
            _leer(destino, respuesta, estado)
            return cerrar_resultado(estado)
    except ProveedorError:
        raise
    except (socket.timeout, TimeoutError):
        error = "tiempo de espera agotado (%g s)" % destino.timeout
    except Exception:
        error = "error de red al llamar al proveedor"
    raise ProveedorError(error)
