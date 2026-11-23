"""Titulo automatico de un chat nuevo (10, seccion 2).

Al primer envio de un chat con `title_auto` (el borrador de la pagina),
el envio llama a TituloAuto.iniciar justo antes de la llamada principal.
Eso lanza en un hilo aparte otra llamada al mismo modelo, con la
instruccion de templates/titulo_api.md y SOLO el mensaje del humano ya
ofuscado y los nombres de archivo alias (nunca el codigo). La respuesta
principal no espera al titulo.

Seguridad: el pedido del titulo pasa por el mismo escaneo de fugas que
el envio (si da errores, o el envio se forzo con fugas, no se pide
titulo). El titulo recibido se restaura con restore_prose y se limpia
(una linea, sin comillas ni markdown, tope MAX_TITULO caracteres).

Aplicacion: el hilo espera a que el envio termine (terminar(ok)); si el
envio no se guardo, descarta el titulo. Si se guardo, bajo el lock del
chat relee el chat y solo pone el titulo si `title_auto` sigue en True
(renombrar a mano lo pone en False). Falla, timeout o titulo vacio: el
chat se queda con el titulo provisional, sin error visible. Los tokens
de la llamada, si el proveedor los informa, van en
meta["tokens_titulo"] del primer mensaje y suman al total del chat.
"""

from __future__ import annotations

import dataclasses
import logging
import re
import threading

from .carpeta import _scan_written_text
from .chats import ChatError
from .proveedor import ProveedorError, llamar_completo
from .restore import restore_prose
from .template import load_api_titulo
from .textproc import Report

MAX_TITULO = 60
MAX_TOKENS_TITULO = 64
# Tope de espera a que el envio termine (s); despues el titulo se descarta.
ESPERA_ENVIO = 900
SIN_MENSAJE_TITULO = "(sin mensaje; solo archivos)"

_log = logging.getLogger(__name__)

PREFIJO_RE = re.compile(r"^(?:titulo|title)\s*:\s*", re.IGNORECASE)
LISTA_RE = re.compile(r"^(?:[-*+]|\d+[.)])\s+")
COMILLAS = "\"'`" + "".join(map(chr, (0x201C, 0x201D, 0x2018, 0x2019, 0xAB, 0xBB)))


def _recortar(linea: str) -> str:
    """Tope de MAX_TITULO caracteres, cortando en un espacio si se puede."""
    if len(linea) <= MAX_TITULO:
        return linea
    trozo = linea[: MAX_TITULO + 1]
    corte = trozo.rsplit(" ", 1)[0] if " " in trozo else ""
    return corte if len(corte) >= MAX_TITULO // 2 else linea[:MAX_TITULO]


def limpiar_titulo(texto: str) -> str:
    """Primera linea no vacia, sin markdown, comillas, prefijo "Titulo:"
    ni puntuacion final; espacios colapsados y tope MAX_TITULO."""
    lineas = [l.strip() for l in (texto or "").replace("\r", "\n").split("\n")]
    lineas = [l for l in lineas if l]
    if not lineas:
        return ""
    linea = lineas[0].lstrip("#> \t")
    linea = LISTA_RE.sub("", linea)
    linea = linea.replace("**", "").replace("`", "").replace("*", "")
    linea = PREFIJO_RE.sub("", linea.strip())
    linea = " ".join(linea.strip().strip(COMILLAS).split())
    linea = _recortar(linea.rstrip(" .:;,"))
    return linea.rstrip(" .:;,").strip(COMILLAS).strip()


def armar_pedido(prompt_obf: str, archivos) -> tuple:
    """(sistema, mensajes) del pedido de titulo: la instruccion y solo el
    mensaje ofuscado y los nombres de archivo alias."""
    contenido = "Mensaje:\n" + ((prompt_obf or "").strip() or SIN_MENSAJE_TITULO)
    if archivos:
        contenido += "\n\nArchivos: " + ", ".join(archivos)
    return load_api_titulo(), [{"role": "user", "content": contenido}]


class TituloAuto:
    """Pedido del titulo automatico de un chat (ver el docstring del modulo)."""

    def __init__(self, store, candado, chat_id: str):
        self.store = store
        self.candado = candado
        self.chat_id = chat_id
        self.hilo = None
        # (sistema, mensajes) que salieron, o None si no se pidio (pruebas).
        self.pedido = None
        self._fin = threading.Event()
        self._ok = False

    def iniciar(self, destino, key, prompt_obf, archivos, work, message, report) -> bool:
        """Lanza el hilo del titulo; True si pide el titulo al modelo.

        Sin pedido (fugas en el envio o en el pedido) el hilo igual corre
        para apagar `title_auto` cuando el envio se guarde."""
        sistema, mensajes = armar_pedido(prompt_obf, archivos)
        pedir = not report.errors
        if pedir:
            revision = Report()
            revision.plain_words_matching = list(report.plain_words_matching)
            texto = sistema + "\n\n" + mensajes[0]["content"]
            _scan_written_text(texto, work, message, revision, Report())
            pedir = not revision.errors
        if pedir:
            self.pedido = (sistema, mensajes)
            destino = dataclasses.replace(
                destino, max_tokens=MAX_TOKENS_TITULO, razonamiento_pedir="default")
        else:
            destino = None
        self.hilo = threading.Thread(
            target=self._correr, args=(destino, key, sistema, mensajes), daemon=True)
        self.hilo.start()
        return pedir

    def terminar(self, ok: bool) -> None:
        """El envio termino: ok=True si el chat quedo guardado."""
        self._ok = bool(ok)
        self._fin.set()

    def esperar(self, timeout=None) -> None:
        """Espera al hilo (pruebas)."""
        if self.hilo is not None:
            self.hilo.join(timeout)

    def _correr(self, destino, key, sistema, mensajes) -> None:
        titulo_obf = uso = None
        if destino is not None:
            try:
                titulo_obf, uso, _ = llamar_completo(destino, key, sistema, mensajes)
            except ProveedorError:
                _log.info("titulo automatico: la llamada fallo")
            except Exception:  # nunca rompe el envio ni el servidor
                _log.info("titulo automatico: error inesperado")
        if not self._fin.wait(ESPERA_ENVIO) or not self._ok:
            return
        try:
            self._aplicar(titulo_obf, uso)
        except (ChatError, OSError):
            _log.info("titulo automatico: no se pudo guardar")

    def _aplicar(self, titulo_obf, uso) -> None:
        """Bajo el lock del chat: titulo restaurado y limpio, si sigue
        pendiente (no lo pisa un renombre manual)."""
        with self.candado:
            chat = self.store.load(self.chat_id)
            if not chat.title_auto:
                return
            titulo = limpiar_titulo(restore_prose(titulo_obf or "", chat.mapping).text)
            if titulo:
                chat.title = titulo
            primero = next((t for t in chat.turns if t.role == "mensaje"), None)
            if uso and primero is not None:
                primero.meta["tokens_titulo"] = dict(uso)
            chat.title_auto = False
            self.store.save(chat, touch=False)
