"""Servidor local de la pagina (06).

ThreadingHTTPServer de la libreria estandar, enlazado solo a
127.0.0.1. Defensas: valida el header Host (DNS rebinding), exige un
token por arranque en el header X-Token de toda ruta /api/*, limita el
cuerpo a 5 MB y sirve solo la lista blanca de rutas estaticas. Los
logs quedan silenciosos: nunca se imprimen cuerpos, codigo ni nombres.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from . import ajustes_key, lenguajes
from .lenguajes import perfiles
from .api import preview_turn_api, send_turn_api
from .bautizo import bautizar
from .carpeta import Fragment, collect_changes, preview_turn, send_turn
from .chats import (
    ARCHIVED_MESSAGE,
    CHAT_ID_RE,
    ChatError,
    ChatStore,
    TITULO_NUEVO,
    check_paths,
    validate_id,
)
from .config import (
    DEFAULT_PORT,
    default_home,
    default_workspace_root,
    load_config,
    maintenance_days,
)
from .textproc import Options
from .titulo import AutoTitle
from .views import (
    api_preview_view,
    api_result_view,
    bloque_view,
    chat_view,
    collect_view,
    config_view,
    preview_view,
    send_result_view,
)

WEB_DIR = Path(__file__).resolve().parent / "web"
MAX_BODY = 5 * 1024 * 1024
# Un cuerpo demasiado grande se lee y descarta hasta este tope antes de
# responder 413, para que el cliente reciba la respuesta y no un reset.
MAX_DESCARTE = 64 * 1024 * 1024
TOKEN_MARK = "__CODEVEIL_TOKEN__"
# GET /api/chats/<id>/bloques/<block_id>: versiones de un fragmento.
BLOQUE_RE = re.compile(r"^/api/chats/([^/]+)/bloques/(b[0-9]{1,6})$")
# POST /api/chats/nuevo/<accion>: chat en borrador (todavia no existe en
# disco); enviar lo crea solo si el envio sale bien.
BORRADOR_RE = re.compile(r"^/api/chats/nuevo/(previsualizar|enviar)$")
ESTATICOS = {
    "app.js": "text/javascript; charset=utf-8",
    "core.js": "text/javascript; charset=utf-8",
    "perfiles.js": "text/javascript; charset=utf-8",
    "menu.js": "text/javascript; charset=utf-8",
    "imagenes.js": "text/javascript; charset=utf-8",
    "chats.js": "text/javascript; charset=utf-8",
    "titulo.js": "text/javascript; charset=utf-8",
    "archivados.js": "text/javascript; charset=utf-8",
    "markdown.js": "text/javascript; charset=utf-8",
    "linea.js": "text/javascript; charset=utf-8",
    "panel.js": "text/javascript; charset=utf-8",
    "snippets.js": "text/javascript; charset=utf-8",
    "rangos.js": "text/javascript; charset=utf-8",
    "adjuntos.js": "text/javascript; charset=utf-8",
    "envivo.js": "text/javascript; charset=utf-8",
    "preview.js": "text/javascript; charset=utf-8",
    "recrear.js": "text/javascript; charset=utf-8",
    "bloques.js": "text/javascript; charset=utf-8",
    "arranque.js": "text/javascript; charset=utf-8",
    "ajustes_nav.js": "text/javascript; charset=utf-8",
    "ajustes.js": "text/javascript; charset=utf-8",
    "ajustes_prov.js": "text/javascript; charset=utf-8",
    "style.css": "text/css; charset=utf-8",
}
ACCIONES = (
    "previsualizar",
    "enviar",
    "recoger",
    "reconstruir",
    "nuevo-resuelto",
    "editar",
    "titulo",
    "archivar",
    "desarchivar",
    # Alias por compatibilidad de "archivar" y "desarchivar".
    "cerrar",
    "reabrir",
)
ALIAS_ACCIONES = {"cerrar": "archivar", "reabrir": "desarchivar"}
# Acciones que un chat archivado (solo lectura) rechaza con 400.
ACCIONES_ESCRITURA = ("previsualizar", "enviar", "reconstruir")
# Segundos entre dos mantenimientos de chats mientras el servidor corre.
INTERVALO_MANTENIMIENTO = 3600


class InvalidRequest(Exception):
    """Peticion malformada; el codigo indica el estado HTTP."""

    def __init__(self, codigo: int, mensaje: str):
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje


class Application:
    """Estado del servidor: configuracion, chats y token por arranque."""

    def __init__(self, home, config: dict, store: ChatStore):
        self.home = str(home)
        self.config = dict(config or {})
        self.store = store
        self.token = secrets.token_urlsafe(32)
        self._candados = {}
        self._candado_global = threading.Lock()
        self._candado_mantenimiento = threading.Lock()
        self._ultimo_mantenimiento = None
        # Reloj monotono inyectable (pruebas).
        self.reloj = time.monotonic

    def mantener(self, forzar: bool = False) -> dict:
        """Mantenimiento de chats (archivar y borrar, 10 seccion 3), como
        mucho una vez cada INTERVALO_MANTENIMIENTO segundos salvo forzar.
        Devuelve el resultado de ChatStore.maintain o None si no toco."""
        with self._candado_mantenimiento:
            ahora = self.reloj()
            ultimo = self._ultimo_mantenimiento
            if not forzar and ultimo is not None and ahora - ultimo < INTERVALO_MANTENIMIENTO:
                return None
            self._ultimo_mantenimiento = ahora
            archivar, borrar = maintenance_days(self.config)
            try:
                return self.store.maintain(archivar, borrar)
            except (ChatError, OSError):
                return None

    def candado(self, chat_id: str):
        """Lock por chat: un solo envio api a la vez sobre el mismo chat."""
        with self._candado_global:
            return self._candados.setdefault(chat_id, threading.Lock())

    @property
    def workspace_root(self) -> str:
        return str(self.config.get("workspace_root") or "")

    def terminos_precargados(self) -> list:
        """Terminos personales de CODEVEIL_HOME/terminos.txt."""
        return _leer_lista(Path(self.home) / "terminos.txt")

    def usuario_nombres(self) -> list:
        """Nombres personales de CODEVEIL_HOME/usuario.txt."""
        return _leer_lista(Path(self.home) / "usuario.txt")

    def config_json(self) -> dict:
        """Configuracion visible para la pagina, con listas precargadas."""
        datos = config_view(self.config)
        datos["terminos_txt"] = self.terminos_precargados()
        datos["usuario_txt"] = self.usuario_nombres()
        datos["lenguajes"] = lenguajes.para_config()
        datos["perfiles"] = perfiles.para_config()
        datos["perfil_por_defecto"] = perfiles.DEFECTO
        for proveedor in datos["proveedores"]:
            # Solo un booleano: la key nunca sale (ni parte de ella).
            proveedor["key_configurada"] = self.key_configurada(proveedor["nombre"])
        return datos

    def key_configurada(self, nombre: str) -> bool:
        """True si hay key (archivo o variable de entorno) para el proveedor."""
        if not ajustes_key.NOMBRE_RE.match(nombre or ""):
            return False
        return ajustes_key.estado_key(self.home, nombre)["estado"] != "sin_configurar"


def _leer_lista(path: Path) -> list:
    """Lineas de texto de una lista local, sin vacias ni comentarios."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    lineas = []
    for linea in text.split("\n"):
        linea = linea.strip()
        if linea and not linea.startswith("#"):
            lineas.append(linea)
    return lineas


class CodeveilServer(ThreadingHTTPServer):
    """Servidor enlazado a 127.0.0.1 (06, seccion 1)."""

    daemon_threads = True
    allow_reuse_address = True


def crear_servidor(home, config: dict = None, puerto=None) -> CodeveilServer:
    """Crea el servidor en 127.0.0.1; puerto 0 para pruebas."""
    config = dict(config or {})
    if not config.get("workspace_root"):
        config["workspace_root"] = str(default_workspace_root())
    server = CodeveilServer(
        ("127.0.0.1", int(puerto if puerto is not None else 8765)), RequestHandler
    )
    server.app = Application(home, config, ChatStore(home))
    return server


class LiveStreamWriter:
    """Escritor NDJSON de un envio en vivo: cabeceras al primer evento,
    una linea JSON por evento, conexion cerrada al final (HTTP/1.0, sin
    Content-Length). Un fallo de escritura (pagina cerrada) no corta el
    envio: solo deja de escribir."""

    def __init__(self, manejador):
        self.manejador = manejador
        self.iniciado = False
        self.roto = False

    def evento(self, tipo: str, datos: dict) -> None:
        linea = {"evento": tipo}
        linea.update(datos)
        self.escribir(linea)

    def escribir(self, datos: dict) -> None:
        if not self.iniciado:
            self._cabeceras()
        if self.roto:
            return
        try:
            cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8") + b"\n"
            self.manejador.wfile.write(cuerpo)
            self.manejador.wfile.flush()
        except OSError:
            self.roto = True

    def _cabeceras(self) -> None:
        self.iniciado = True
        m = self.manejador
        m.close_connection = True
        try:
            m.send_response(200)
            m.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            m.send_header("Cache-Control", "no-store")
            m.send_header("X-Content-Type-Options", "nosniff")
            m.send_header("Referrer-Policy", "no-referrer")
            m.send_header("Connection", "close")
            m.end_headers()
        except OSError:
            self.roto = True


class RequestHandler(BaseHTTPRequestHandler):
    """Atiende GET, POST y DELETE con la seguridad de 06, seccion 2."""

    server_version = "codeveil"

    # No-op: nunca se imprimen cuerpos, codigo ni nombres (06, seccion 1).
    def log_message(self, formato, *argumentos):
        return

    @property
    def app(self) -> Application:
        return self.server.app

    # ------------------------------------------------------------------
    # Respuestas
    # ------------------------------------------------------------------

    def _responder(self, codigo: int, cuerpo: bytes, tipo: str, html: bool = False) -> None:
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if getattr(self, "_cerrar", False):
            self.send_header("Connection", "close")
        if html:
            self.send_header("Content-Security-Policy", "default-src 'self'")
        self.end_headers()
        if cuerpo:
            self.wfile.write(cuerpo)

    def _json(self, codigo: int, datos) -> None:
        self._responder(
            codigo,
            json.dumps(datos, ensure_ascii=False).encode("utf-8"),
            "application/json; charset=utf-8",
        )

    def _error(self, codigo: int, mensaje: str) -> None:
        # Un rechazo temprano (host, ruta, token) deja el cuerpo sin leer;
        # en Windows cerrar el socket asi manda RST y el cliente pierde la
        # respuesta. Se descarta el cuerpo antes de responder.
        if not getattr(self, "_cuerpo_leido", False):
            try:
                largo = int(self.headers.get("Content-Length") or 0)
            except (ValueError, AttributeError):
                largo = 0
            if largo > 0:
                self._descartar(largo)
        self._json(codigo, {"error": mensaje})

    # ------------------------------------------------------------------
    # Seguridad de entrada
    # ------------------------------------------------------------------

    def _host_valido(self) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        if host in ("127.0.0.1", "localhost"):
            return True
        return host.startswith(("127.0.0.1:", "localhost:"))

    def _token_valido(self) -> bool:
        recibido = self.headers.get("X-Token") or ""
        return bool(recibido) and secrets.compare_digest(recibido, self.app.token)

    def _cuerpo(self) -> dict:
        try:
            largo = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise InvalidRequest(400, "longitud de cuerpo invalida")
        if largo > MAX_BODY:
            self._descartar(largo)
            raise InvalidRequest(413, "cuerpo demasiado grande (maximo 5 MB)")
        bruto = self.rfile.read(largo) if largo > 0 else b""
        self._cuerpo_leido = True
        try:
            datos = json.loads(bruto.decode("utf-8") if bruto else "{}")
        except (ValueError, UnicodeDecodeError):
            raise InvalidRequest(400, "JSON invalido")
        if not isinstance(datos, dict):
            raise InvalidRequest(400, "JSON invalido")
        return datos

    def _descartar(self, largo: int) -> None:
        """Lee y descarta un cuerpo rechazado (hasta MAX_DESCARTE).

        Sin esto el servidor responde 413 con datos sin leer en el
        socket y algunos sistemas (Windows) resetean la conexion antes
        de que el cliente lea la respuesta. La conexion se cierra
        despues de responder.
        """
        self._cerrar = True
        self.close_connection = True
        self._cuerpo_leido = True
        restante = min(largo, MAX_DESCARTE)
        try:
            self.connection.settimeout(10)
            while restante > 0:
                trozo = self.rfile.read(min(65536, restante))
                if not trozo:
                    break
                restante -= len(trozo)
        except OSError:
            pass

    def _partes(self, ruta: str):
        """Id y accion de /api/chats/<id>(/<accion>)?; 400 si el id no es valido."""
        partes = [part for part in ruta.split("/") if part]
        if len(partes) < 3 or partes[0] != "api" or partes[1] != "chats":
            raise InvalidRequest(404, "ruta no encontrada")
        chat_id = partes[2]
        if len(partes) > 4 or not isinstance(chat_id, str) or not re.match(CHAT_ID_RE, chat_id):
            raise InvalidRequest(400, "id de chat invalido")
        accion = partes[3] if len(partes) > 3 else None
        if accion is not None and accion not in ACCIONES:
            raise InvalidRequest(404, "ruta no encontrada")
        return chat_id, accion

    # ------------------------------------------------------------------
    # GET
    # ------------------------------------------------------------------

    def do_GET(self):
        try:
            self._atender_get()
        except InvalidRequest as error:
            self._error(error.codigo, error.mensaje)
        except ChatError as error:
            self._error(400, str(error))
        except OSError:
            self._error(400, "no se pudo leer el recurso")
        except Exception:
            self._error(400, "error interno")

    def _atender_get(self):
        if not self._host_valido():
            return self._error(403, "host no permitido")
        ruta = urlparse(self.path).path
        if ruta == "/":
            html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
            html = html.replace(TOKEN_MARK, self.app.token)
            return self._responder(
                200, html.encode("utf-8"), "text/html; charset=utf-8", html=True
            )
        if ruta.startswith("/static/"):
            nombre = ruta[len("/static/"):]
            if nombre not in ESTATICOS:
                return self._error(404, "ruta no encontrada")
            text = (WEB_DIR / nombre).read_text(encoding="utf-8")
            return self._responder(200, text.encode("utf-8"), ESTATICOS[nombre])
        if ruta.startswith("/api/"):
            if not self._token_valido():
                return self._error(403, "token invalido")
            if ruta == "/api/config":
                return self._json(200, self.app.config_json())
            if ruta == "/api/ajustes":
                return self._json(200, ajustes_key.vista(self.app))
            if ruta == "/api/chats":
                self.app.mantener()
                return self._json(200, self.app.store.list())
            bloque = BLOQUE_RE.match(ruta)
            if bloque is not None:
                validate_id(bloque.group(1))
                chat = self.app.store.load(bloque.group(1))
                return self._json(200, bloque_view(chat, bloque.group(2)))
            if ruta.startswith("/api/chats/"):
                chat_id, accion = self._partes(ruta)
                if accion == "titulo":
                    return self._json(200, self._titulo(chat_id))
                if accion is not None:
                    return self._error(405, "metodo no permitido")
                return self._json(200, chat_view(self.app.store.load(chat_id), self.app.config))
        return self._error(404, "ruta no encontrada")

    # ------------------------------------------------------------------
    # POST
    # ------------------------------------------------------------------

    def do_POST(self):
        try:
            self._atender_post()
        except InvalidRequest as error:
            self._error(error.codigo, error.mensaje)
        except ChatError as error:
            self._error(400, str(error))
        except Exception:
            self._error(400, "error interno")

    def _atender_post(self):
        if not self._host_valido():
            return self._error(403, "host no permitido")
        ruta = urlparse(self.path).path
        if not ruta.startswith("/api/"):
            return self._error(404, "ruta no encontrada")
        if not self._token_valido():
            return self._error(403, "token invalido")
        datos = self._cuerpo()
        if ruta.startswith("/api/ajustes"):
            return self._json(*ajustes_key.atender_post(self.app, ruta, datos))
        if ruta == "/api/chats":
            return self._crear_chat(datos)
        borrador = BORRADOR_RE.match(ruta)
        if borrador is not None:
            return self._borrador(borrador.group(1), datos)
        if ruta.startswith("/api/chats/"):
            chat_id, accion = self._partes(ruta)
            if accion is None:
                return self._error(404, "ruta no encontrada")
            return self._accion_chat(chat_id, accion, datos)
        return self._error(404, "ruta no encontrada")

    def _nuevo_chat(self, datos: dict, mode: str):
        """Chat nuevo en memoria (sin guardar). Un chat api sin titulo
        queda con el provisional y `title_auto` (titulo automatico al
        primer envio, titulo.py)."""
        terms = datos.get("terms")
        if terms is not None and not isinstance(terms, list):
            raise InvalidRequest(400, "terminos invalidos")
        # Perfil desconocido: ChatError de store.create (400).
        perfil = datos.get("perfil")
        titulo = str(datos.get("title") or "").strip()
        auto = not titulo and mode == "api"
        chat = self.app.store.create(
            TITULO_NUEVO if auto else titulo,
            str(datos.get("goal") or ""),
            mode,
            [str(t) for t in (terms or [])],
            None if perfil is None else str(perfil),
        )
        chat.title_auto = auto
        return chat

    def _crear_chat(self, datos: dict) -> None:
        mode = str(datos.get("mode") or "api")
        if mode not in ("carpeta", "api"):
            raise InvalidRequest(400, "modo de chat invalido")
        chat = self._nuevo_chat(datos, mode)
        self.app.store.save(chat)
        self._json(200, chat_view(chat, self.app.config))

    def _borrador(self, accion: str, datos: dict) -> None:
        """Revisar o enviar sobre el chat en borrador de la pagina. El
        chat se arma en memoria con el perfil y los terminos del cuerpo
        (titulo provisional y automatico); Revisar nunca lo guarda y
        Enviar lo guarda solo si el envio sale bien (send_turn_api guarda
        al final). Si falla, no queda nada en disco."""
        datos = dict(datos)
        datos.pop("title", None)
        datos.pop("goal", None)
        chat = self._nuevo_chat(datos, "api")
        if accion == "previsualizar":
            return self._previsualizar(chat, datos)
        with self.app.candado(chat.id):
            return self._enviar(chat, datos, "enviar")

    def _titulo(self, chat_id: str) -> dict:
        """Vista minima para el sondeo del titulo automatico."""
        chat = self.app.store.load(chat_id)
        return {"id": chat.id, "title": chat.title, "title_auto": bool(chat.title_auto)}

    def _accion_chat(self, chat_id: str, accion: str, datos: dict) -> None:
        accion = ALIAS_ACCIONES.get(accion, accion)
        if accion == "editar":
            # Bajo el lock: no lo pisa un envio en curso ni el titulo
            # automatico (titulo.py), que solo escribe si title_auto sigue.
            with self.app.candado(chat_id):
                return self._editar(self.app.store.load(chat_id), datos)
        if accion in ("enviar", "reconstruir", "nuevo-resuelto"):
            # Un envio api tarda: se serializa por chat y se relee dentro.
            # Bautizar un NEW_ cambia el mapa: tambien espera al envio en
            # curso para que su guardado no lo pise.
            with self.app.candado(chat_id):
                chat = self.app.store.load(chat_id)
                self._exigir_activo(chat, accion)
                if accion == "nuevo-resuelto":
                    return self._nuevo_resuelto(chat, datos)
                return self._enviar(chat, datos, accion)
        chat = self.app.store.load(chat_id)
        self._exigir_activo(chat, accion)
        if accion == "previsualizar":
            return self._previsualizar(chat, datos)
        if accion == "recoger":
            return self._recoger(chat)
        if accion in ("archivar", "desarchivar"):
            return self._archivar(chat, accion == "archivar")
        return self._error(404, "ruta no encontrada")

    def _editar(self, chat, datos: dict) -> None:
        """Nombre y objetivo. Cambiar el nombre a mano cancela el titulo
        automatico pendiente."""
        titulo = str(datos.get("title") or "")
        if titulo != chat.title:
            chat.title_auto = False
        chat.title = titulo
        chat.goal = str(datos.get("goal") or "")
        self.app.store.save(chat)
        return self._json(200, chat_view(chat, self.app.config))

    @staticmethod
    def _exigir_activo(chat, accion: str) -> None:
        """Un chat archivado es solo lectura: 400 al escribir en el."""
        if accion in ACCIONES_ESCRITURA and chat.archived:
            raise InvalidRequest(400, ARCHIVED_MESSAGE)

    def _archivar(self, chat, archivar: bool) -> None:
        """Archivar no cuenta como actividad; desarchivar si (asi el
        mantenimiento no lo vuelve a archivar al instante)."""
        if archivar:
            if not chat.archived:
                chat.archive()
                self.app.store.save(chat, touch=False)
        else:
            chat.unarchive()
            self.app.store.save(chat)
        return self._json(
            200, {"ok": True, "status": chat.status, "archived_at": chat.archived_at}
        )

    def _previsualizar(self, chat, datos: dict) -> None:
        if chat.mode == "api":
            resultado = preview_turn_api(
                chat,
                str(datos.get("message") or ""),
                self._fragmentos(datos),
                Options(),
                rebuild=bool(datos.get("rebuild")),
            )
            return self._json(200, api_preview_view(resultado))
        resultado = preview_turn(
            chat,
            str(datos.get("message") or ""),
            self._fragmentos(datos),
            Options(),
            self.app.workspace_root,
            config=self.app.config,
        )
        self._json(200, preview_view(resultado))

    def _enviar_api(self, chat, datos: dict, accion: str, al_avanzar=None):
        """Envio api; en el primer envio de un chat con titulo automatico
        pendiente, pide tambien el titulo en paralelo (titulo.py)."""
        titulo = None
        if accion == "enviar" and chat.title_auto and not chat.turns:
            titulo = AutoTitle(self.app.store, self.app.candado(chat.id), chat.id)
        ok = False
        try:
            resultado = self._send_turn(chat, datos, accion, al_avanzar, titulo)
            ok = resultado.ok
        finally:
            if titulo is not None:
                titulo.terminar(ok)
        return resultado

    def _send_turn(self, chat, datos, accion, al_avanzar, titulo):
        return send_turn_api(
            chat,
            str(datos.get("message") or ""),
            self._fragmentos(datos),
            Options(),
            self.app.config,
            self.app.home,
            proveedor=str(datos.get("proveedor") or "") or None,
            modelo=str(datos.get("modelo") or "") or None,
            force=bool(datos.get("force")),
            rebuild=accion == "reconstruir",
            store=self.app.store,
            resumen=accion == "reconstruir" and datos.get("resumen") is True,
            al_avanzar=al_avanzar,
            titulo=titulo,
        )

    def _pide_en_vivo(self) -> bool:
        """?stream=1 en /enviar o /reconstruir: respuesta NDJSON en vivo."""
        return "stream=1" in (urlparse(self.path).query or "").split("&")

    def _enviar_en_vivo(self, chat, datos: dict, accion: str) -> None:
        """Envio api en vivo (application/x-ndjson, un JSON por linea):
        eventos razonamiento y texto ({"mas"} o {"todo"}, ya restaurados)
        mientras el modelo responde, y al final fin con el mismo JSON que
        devuelve /enviar (resultado) o error. Un error antes del primer
        evento sale como siempre (JSON con su codigo HTTP). Si la pagina
        se desconecta, el envio sigue y se guarda igual que sin streaming.
        """
        flujo = LiveStreamWriter(self)
        try:
            resultado = self._enviar_api(chat, datos, accion, al_avanzar=flujo.evento)
        except ChatError as error:
            if not flujo.iniciado:
                raise
            return flujo.escribir({"evento": "error", "error": str(error)})
        except Exception:
            if not flujo.iniciado:
                raise
            return flujo.escribir({"evento": "error", "error": "error interno"})
        flujo.escribir({"evento": "fin", "resultado": _vista_envio(chat, resultado)})

    def _enviar(self, chat, datos: dict, accion: str = "enviar") -> None:
        if chat.mode == "api":
            if self._pide_en_vivo():
                return self._enviar_en_vivo(chat, datos, accion)
            return self._json(200, _vista_envio(chat, self._enviar_api(chat, datos, accion)))
        if accion == "reconstruir":
            return self._error(400, "recrear contexto solo funciona en chats api")
        resultado = send_turn(
            chat,
            str(datos.get("message") or ""),
            self._fragmentos(datos),
            Options(),
            self.app.workspace_root,
            force=bool(datos.get("force")),
            resolutions=datos.get("resolutions") or None,
            config=self.app.config,
            store=self.app.store,
        )
        self._json(200, send_result_view(resultado))

    def _recoger(self, chat) -> None:
        if chat.mode != "carpeta":
            return self._error(400, "recoger solo funciona en modo carpeta")
        resultado = collect_changes(chat, self.app.config, self.app.store)
        self._json(200, collect_view(resultado))

    def _nuevo_resuelto(self, chat, datos: dict) -> None:
        """Sin real_name: ignorar el NEW_ (resolved_new). Con real_name:
        bautizarlo con su nombre real en el mapa del chat (bautizo.py)."""
        nombre = str(datos.get("name") or "").strip()
        if not nombre or "/" in nombre or "\\" in nombre or ".." in nombre:
            raise InvalidRequest(400, "nombre invalido")
        if "real_name" in datos:
            real = bautizar(chat, nombre, str(datos.get("real_name") or ""))
            self.app.store.save(chat)
            return self._json(200, {"ok": True, "real_name": real})
        if nombre not in chat.resolved_new:
            chat.resolved_new.append(nombre)
        self.app.store.save(chat)
        self._json(200, {"ok": True})

    @staticmethod
    def _fragmentos(datos: dict) -> list:
        """Fragment desde el JSON de la pagina (10, seccion 4)."""
        fragmentos = []
        for item in datos.get("fragments") or []:
            if not isinstance(item, dict):
                raise InvalidRequest(400, "fragmento invalido")
            fragmentos.append(
                Fragment(
                    filename=str(item.get("filename") or ""),
                    code=str(item.get("code") or ""),
                    label=str(item.get("label") or ""),
                    mode=str(item.get("mode") or "auto"),
                )
            )
        return fragmentos

    # ------------------------------------------------------------------
    # DELETE
    # ------------------------------------------------------------------

    def do_DELETE(self):
        try:
            self._atender_delete()
        except InvalidRequest as error:
            self._error(error.codigo, error.mensaje)
        except ChatError as error:
            self._error(400, str(error))
        except Exception:
            self._error(400, "error interno")

    def _atender_delete(self):
        if not self._host_valido():
            return self._error(403, "host no permitido")
        ruta = urlparse(self.path).path
        if not ruta.startswith(("/api/chats/", "/api/ajustes/")):
            return self._error(404, "ruta no encontrada")
        if not self._token_valido():
            return self._error(403, "token invalido")
        if ruta.startswith("/api/ajustes/"):
            return self._json(*ajustes_key.atender_delete(self.app, ruta))
        chat_id, accion = self._partes(ruta)
        if accion is not None:
            return self._error(404, "ruta no encontrada")
        avisos = self.app.store.delete(chat_id)
        self._json(200, {"ok": True, "avisos": avisos})


def _vista_envio(chat, resultado) -> dict:
    """Resultado de un envio api con el id del chat si salio bien (un
    borrador recien creado lo necesita para abrirse)."""
    vista = api_result_view(resultado)
    vista["chat_id"] = chat.id if resultado.ok else None
    return vista


def lanzar_servidor(puerto=None, abrir: bool = False) -> int:
    """Arranca el servidor en 127.0.0.1 (06, seccion 2).

    Ejecuta check_paths y el mantenimiento de chats (archivar y borrar;
    mientras corre, se repite al listar chats, como mucho una vez por
    hora); imprime solo la URL y
    la ruta de workspace_root. Devuelve 1 ante configuracion invalida o
    puerto ocupado.
    """
    home = default_home()
    config = load_config(home)
    if puerto is None:
        try:
            puerto = int(config.get("port"))
        except (TypeError, ValueError):
            puerto = DEFAULT_PORT
    workspace_root = str(config.get("workspace_root") or default_workspace_root())
    try:
        avisos = check_paths(home, workspace_root, config.get("ai_root"))
    except ChatError as error:
        print("error de carpetas: %s" % error)
        return 1
    for aviso in avisos:
        print(aviso)
    store = ChatStore(home)
    archivar, borrar = maintenance_days(config)
    try:
        store.maintain(archivar, borrar)
    except (ChatError, OSError):
        pass
    try:
        servidor = crear_servidor(home, config, puerto)
    except OSError:
        print("puerto ocupado: %d" % puerto)
        return 1
    url = "http://127.0.0.1:%d/" % servidor.server_address[1]
    print(url)
    print("workspace_root: %s" % servidor.app.config.get("workspace_root"))
    if abrir:
        import webbrowser

        webbrowser.open(url)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()
    return 0
