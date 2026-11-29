"""Local server of the page.

ThreadingHTTPServer from the standard library, bound only to
127.0.0.1. Defenses: validates the Host header (DNS rebinding), requires
a per-start token in the X-Token header of every /api/* route, limits
the body to 5 MB and serves only the whitelist of static routes. Logs
are silent: bodies, code and names are never printed.

The page (which embeds the API token) is served only to the browser that
opened the launch URL printed in the terminal, /?t=<launch secret>: that
request gets an HttpOnly session cookie and a redirect to /. Without the
cookie, / answers 403. On Windows the port is bound exclusively, so a
busy port fails instead of being shared with another process.

Every error answer is {"error": {"code", "message", "params"?}} (see
errors.py); an AI provider HTTP error is passed through as
{"error": {"code": "provider_error", "status", "message"}}.

This module is only the HTTP adapter: it parses paths and bodies, calls
the transport-agnostic operations of service.py and serializes their
results (JSON, or NDJSON for a live send).
"""

from __future__ import annotations

import json
import os
import re
import secrets
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ..chat.chats import CHAT_ID_RE, ChatError, ChatStore, check_paths
from ..configuration.config import DEFAULT_PORT, default_home, load_config, maintenance_days
from ..errors import AppError, ErrorCode, error_payload
from ..i18n import web_locales_script
# MAINTENANCE_INTERVAL is re-exported for the tests and older imports.
from ..service import MAINTENANCE_INTERVAL, CodeveilService  # noqa: F401

WEB_DIR = Path(__file__).resolve().parent
MAX_BODY = 5 * 1024 * 1024
# A body that is too large is read and discarded up to this cap before
# answering 413, so that the client receives the answer and not a reset.
MAX_DISCARD = 64 * 1024 * 1024
TOKEN_MARK = "__CODEVEIL_TOKEN__"
# Session cookie set by the launch URL. The port is part of the name
# because cookies are not isolated by port: two servers on 127.0.0.1 must
# not overwrite each other's cookie.
SESSION_COOKIE = "codeveil_session_%d"
CSP = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
# Answer of / without a valid launch secret or session cookie. Static and
# free of secrets on purpose.
FORBIDDEN_PAGE = (
    b"403 Forbidden\n\n"
    b"Open the URL printed in the terminal where codeveil was started\n"
    b"(it looks like http://127.0.0.1:PORT/?t=...).\n"
)
# GET /api/chats/<id>/blocks/<block_id>: versions of a fragment.
BLOCK_RE = re.compile(r"^/api/chats/([^/]+)/blocks/(b[0-9]{1,6})$")
# POST /api/chats/new/<action>: draft chat (does not exist on disk yet);
# sending creates it only if the send goes well.
DRAFT_RE = re.compile(r"^/api/chats/new/(preview|send)$")
JS_TYPE = "text/javascript; charset=utf-8"
# UI languages: one JSON file per language in codeveil/i18n/ (see README,
# "Translating the UI"). The page loads them all through one generated
# script, so adding a language needs only its JSON file.
LOCALES_ROUTE = "i18n/locales.js"
STATIC_FILES = {
    "theme.js": JS_TYPE,
    "theme_ui.js": JS_TYPE,
    "i18n/i18n.js": JS_TYPE,
    "app.js": JS_TYPE,
    "core.js": JS_TYPE,
    "profiles.js": JS_TYPE,
    "menu.js": JS_TYPE,
    "images.js": JS_TYPE,
    "chats.js": JS_TYPE,
    "title.js": JS_TYPE,
    "archived.js": JS_TYPE,
    "markdown.js": JS_TYPE,
    "timeline.js": JS_TYPE,
    "panel.js": JS_TYPE,
    "snippets.js": JS_TYPE,
    "ranges.js": JS_TYPE,
    "attachments.js": JS_TYPE,
    "live.js": JS_TYPE,
    "preview.js": JS_TYPE,
    "blocks.js": JS_TYPE,
    "startup.js": JS_TYPE,
    "settings_nav.js": JS_TYPE,
    "settings.js": JS_TYPE,
    "settings_providers.js": JS_TYPE,
    "style.css": "text/css; charset=utf-8",
}
ACTIONS = (
    "preview",
    "send",
    "resolve-new",
    "edit",
    "title",
    "archive",
    "unarchive",
    "reasoning",
)


class InvalidRequest(AppError):
    """Malformed request; `status` is the HTTP status."""

    def __init__(self, status: int, code: str, message: str, params: dict = None):
        super().__init__(code, message, params, status)


class Application(CodeveilService):
    """Server state: the application service plus per-start secrets.

    All three secrets are new on every start and never persisted:
    `token` goes in the X-Token header of /api/*, `launch_secret` in the
    launch URL (?t=) and `session_secret` in the session cookie that the
    launch URL sets."""

    def __init__(self, home, config: dict, store: ChatStore):
        super().__init__(home, config, store)
        self.token = secrets.token_urlsafe(32)
        self.launch_secret = secrets.token_urlsafe(32)
        self.session_secret = secrets.token_urlsafe(32)


class CodeveilServer(ThreadingHTTPServer):
    """Server bound to 127.0.0.1.

    On Windows SO_REUSEADDR lets a second process bind the same address
    and port, so it is not set there; SO_EXCLUSIVEADDRUSE is set instead
    and a busy port fails to bind. POSIX keeps SO_REUSEADDR (it only
    skips TIME_WAIT there and does not allow sharing a listening port)."""

    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def launch_url(self) -> str:
        """URL to open the page: carries the launch secret."""
        return "http://127.0.0.1:%d/?t=%s" % (self.server_address[1], self.app.launch_secret)


def create_server(home, config: dict = None, port=None) -> CodeveilServer:
    """Creates the server on 127.0.0.1; port 0 for tests."""
    config = dict(config or {})
    server = CodeveilServer(
        ("127.0.0.1", int(port if port is not None else 8765)), RequestHandler
    )
    server.app = Application(home, config, ChatStore(home))
    return server


class LiveStreamWriter:
    """NDJSON writer of a live send; `event` is the service's
    on_event(kind, data) callback. Headers at the first event, one JSON
    line per event ({"event": kind, **data}), connection closed at the end
    (HTTP/1.0, no Content-Length). A write failure (page closed) does not
    cut the send: it just stops writing."""

    def __init__(self, handler):
        self.handler = handler
        self.started = False
        self.broken = False

    def event(self, kind: str, data: dict) -> None:
        line = {"event": kind}
        line.update(data)
        self.write(line)

    def write(self, data: dict) -> None:
        if not self.started:
            self._headers()
        if self.broken:
            return
        try:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8") + b"\n"
            self.handler.wfile.write(body)
            self.handler.wfile.flush()
        except OSError:
            self.broken = True

    def _headers(self) -> None:
        self.started = True
        h = self.handler
        h.close_connection = True
        try:
            h.send_response(200)
            h.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            h.send_header("Cache-Control", "no-store")
            h.send_header("X-Content-Type-Options", "nosniff")
            h.send_header("Referrer-Policy", "no-referrer")
            h.send_header("Connection", "close")
            h.end_headers()
        except OSError:
            self.broken = True


class RequestHandler(BaseHTTPRequestHandler):
    """Serves GET, POST and DELETE with the security of the page server."""

    server_version = "codeveil"

    # No-op: bodies, code and names are never printed.
    def log_message(self, format, *args):
        return

    @property
    def app(self) -> Application:
        return self.server.app

    # ------------------------------------------------------------------
    # Responses
    # ------------------------------------------------------------------

    def end_headers(self):
        # Every response, including the ones of BaseHTTPRequestHandler
        # (send_error) and the live stream: the page is never framed.
        self.send_header("X-Frame-Options", "DENY")
        super().end_headers()

    def _respond(self, status: int, body: bytes, content_type: str, html: bool = False,
                 headers: dict = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        if getattr(self, "_close", False):
            self.send_header("Connection", "close")
        if html:
            self.send_header("Content-Security-Policy", CSP)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _json(self, status: int, data) -> None:
        self._respond(
            status,
            json.dumps(data, ensure_ascii=False).encode("utf-8"),
            "application/json; charset=utf-8",
        )

    def _error(self, status: int, code: str, message: str, params: dict = None) -> None:
        self._error_payload(status, error_payload(code, message, params))

    def _error_payload(self, status: int, payload: dict) -> None:
        # An early rejection (host, route, token) leaves the body unread;
        # on Windows closing the socket like that sends RST and the client
        # loses the response. The body is discarded before answering.
        if not getattr(self, "_body_read", False):
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except (ValueError, AttributeError):
                length = 0
            if length > 0:
                self._discard(length)
        self._json(status, {"error": payload})

    def _app_error(self, error: AppError) -> None:
        self._error_payload(error.status, error.payload())

    def _not_found(self) -> None:
        self._error(404, ErrorCode.ROUTE_NOT_FOUND, "route not found")

    # ------------------------------------------------------------------
    # Input security
    # ------------------------------------------------------------------

    def _valid_host(self) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        if host in ("127.0.0.1", "localhost"):
            return True
        return host.startswith(("127.0.0.1:", "localhost:"))

    def _valid_token(self) -> bool:
        received = self.headers.get("X-Token") or ""
        return bool(received) and secrets.compare_digest(received, self.app.token)

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise InvalidRequest(400, ErrorCode.INVALID_BODY_LENGTH, "invalid body length")
        if length > MAX_BODY:
            self._discard(length)
            raise InvalidRequest(413, ErrorCode.BODY_TOO_LARGE, "body too large (maximum 5 MB)")
        raw = self.rfile.read(length) if length > 0 else b""
        self._body_read = True
        try:
            data = json.loads(raw.decode("utf-8") if raw else "{}")
        except (ValueError, UnicodeDecodeError):
            raise InvalidRequest(400, ErrorCode.INVALID_JSON, "invalid JSON")
        if not isinstance(data, dict):
            raise InvalidRequest(400, ErrorCode.INVALID_JSON, "invalid JSON")
        return data

    def _discard(self, length: int) -> None:
        """Reads and discards a rejected body (up to MAX_DISCARD).

        Without this the server answers 413 with unread data in the
        socket and some systems (Windows) reset the connection before
        the client reads the answer. The connection is closed after
        answering.
        """
        self._close = True
        self.close_connection = True
        self._body_read = True
        remaining = min(length, MAX_DISCARD)
        try:
            self.connection.settimeout(10)
            while remaining > 0:
                piece = self.rfile.read(min(65536, remaining))
                if not piece:
                    break
                remaining -= len(piece)
        except OSError:
            pass

    def _parts(self, path: str):
        """Id and action of /api/chats/<id>(/<action>)?; 400 if the id is not valid."""
        parts = [part for part in path.split("/") if part]
        if len(parts) < 3 or parts[0] != "api" or parts[1] != "chats":
            raise InvalidRequest(404, ErrorCode.ROUTE_NOT_FOUND, "route not found")
        chat_id = parts[2]
        if len(parts) > 4 or not isinstance(chat_id, str) or not re.fullmatch(CHAT_ID_RE, chat_id):
            raise InvalidRequest(400, ErrorCode.INVALID_CHAT_ID, "invalid chat id")
        action = parts[3] if len(parts) > 3 else None
        if action is not None and action not in ACTIONS:
            raise InvalidRequest(404, ErrorCode.ROUTE_NOT_FOUND, "route not found")
        return chat_id, action

    # ------------------------------------------------------------------
    # GET
    # ------------------------------------------------------------------

    def do_GET(self):
        try:
            self._handle_get()
        except AppError as error:
            self._app_error(error)
        except OSError:
            self._error(400, ErrorCode.RESOURCE_UNREADABLE, "could not read the resource")
        except Exception:
            self._error(400, ErrorCode.INTERNAL_ERROR, "internal error")

    def _handle_get(self):
        if not self._valid_host():
            return self._error(403, ErrorCode.HOST_NOT_ALLOWED, "host not allowed")
        url = urlparse(self.path)
        path = url.path
        if path == "/":
            return self._page(url.query)
        if path.startswith("/static/"):
            name = path[len("/static/"):]
            if name == LOCALES_ROUTE:
                return self._respond(200, web_locales_script().encode("utf-8"), JS_TYPE)
            if name not in STATIC_FILES:
                return self._not_found()
            text = (WEB_DIR / name).read_text(encoding="utf-8")
            return self._respond(200, text.encode("utf-8"), STATIC_FILES[name])
        if path.startswith("/api/"):
            if not self._valid_token():
                return self._error(403, ErrorCode.INVALID_TOKEN, "invalid token")
            service = self.app
            if path == "/api/config":
                return self._json(200, service.config_json())
            if path == "/api/settings":
                return self._json(200, service.settings_view())
            if path == "/api/chats":
                return self._json(200, service.list_chats())
            block = BLOCK_RE.match(path)
            if block is not None:
                return self._json(200, service.block(block.group(1), block.group(2)))
            if path.startswith("/api/chats/"):
                chat_id, action = self._parts(path)
                if action == "title":
                    return self._json(200, service.chat_title(chat_id))
                if action is not None:
                    return self._error(
                        405, ErrorCode.METHOD_NOT_ALLOWED, "method not allowed")
                return self._json(200, service.load_chat(chat_id))
        return self._not_found()

    def _page(self, query: str) -> None:
        """GET /: launch secret -> cookie and redirect; cookie -> page
        with the API token; anything else -> static 403."""
        secrets_given = parse_qs(query, keep_blank_values=True).get("t")
        if secrets_given is not None:
            if len(secrets_given) == 1 and _same(secrets_given[0], self.app.launch_secret):
                cookie = "%s=%s; HttpOnly; SameSite=Strict; Path=/" % (
                    self._cookie_name(), self.app.session_secret)
                # The redirect takes the secret out of the address bar and history.
                return self._respond(302, b"", "text/plain; charset=utf-8",
                                     headers={"Location": "/", "Set-Cookie": cookie})
            return self._forbidden_page()
        if not _same(self._session_cookie(), self.app.session_secret):
            return self._forbidden_page()
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        html = html.replace(TOKEN_MARK, self.app.token)
        return self._respond(
            200, html.encode("utf-8"), "text/html; charset=utf-8", html=True
        )

    def _forbidden_page(self) -> None:
        self._respond(403, FORBIDDEN_PAGE, "text/plain; charset=utf-8", html=True)

    def _cookie_name(self) -> str:
        return SESSION_COOKIE % self.server.server_address[1]

    def _session_cookie(self) -> str:
        """Value of this server's session cookie, or "" if absent."""
        name = self._cookie_name()
        for header in self.headers.get_all("Cookie") or []:
            for pair in header.split(";"):
                key, sep, value = pair.strip().partition("=")
                if sep and key == name:
                    return value.strip()
        return ""

    # ------------------------------------------------------------------
    # POST
    # ------------------------------------------------------------------

    def do_POST(self):
        try:
            self._handle_post()
        except AppError as error:
            self._app_error(error)
        except Exception:
            self._error(400, ErrorCode.INTERNAL_ERROR, "internal error")

    def _handle_post(self):
        if not self._valid_host():
            return self._error(403, ErrorCode.HOST_NOT_ALLOWED, "host not allowed")
        path = urlparse(self.path).path
        if not path.startswith("/api/"):
            return self._not_found()
        if not self._valid_token():
            return self._error(403, ErrorCode.INVALID_TOKEN, "invalid token")
        data = self._body()
        service = self.app
        if path == "/api/settings":
            return self._json(200, service.save_settings(data))
        if path == "/api/settings/key":
            return self._json(200, service.save_key(data))
        if path == "/api/settings/test":
            return self._json(200, service.test_connection(data))
        if path.startswith("/api/settings"):
            return self._not_found()
        if path == "/api/chats":
            return self._json(200, service.create_chat(data))
        draft = DRAFT_RE.match(path)
        if draft is not None:
            if draft.group(1) == "preview":
                return self._json(200, service.draft_preview(data))
            return self._send(lambda on_event: service.draft_send(data, on_event))
        if path.startswith("/api/chats/"):
            chat_id, action = self._parts(path)
            if action is None:
                return self._not_found()
            return self._chat_action(chat_id, action, data)
        return self._not_found()

    def _chat_action(self, chat_id: str, action: str, data: dict) -> None:
        service = self.app
        if action == "send":
            return self._send(lambda on_event: service.send(chat_id, data, on_event))
        handlers = {
            "edit": service.edit_chat,
            "reasoning": service.set_reasoning,
            "resolve-new": service.resolve_new,
            "preview": service.preview,
            "archive": lambda chat_id, data: service.archive(chat_id),
            "unarchive": lambda chat_id, data: service.unarchive(chat_id),
        }
        handler = handlers.get(action)
        if handler is not None:
            return self._json(200, handler(chat_id, data))
        # POST .../title: the chat is still loaded first (a missing chat
        # answers chat_not_found), then the route does not exist.
        service.chat_title(chat_id)
        return self._not_found()

    def _wants_live(self) -> bool:
        """?stream=1 on /send: live NDJSON response."""
        return "stream=1" in (urlparse(self.path).query or "").split("&")

    def _send(self, call) -> None:
        """Plain send (JSON) or live send (?stream=1, application/x-ndjson,
        one JSON per line): the service events (reasoning and text,
        already restored, then done with the same JSON that /send returns,
        or error) are written as they arrive. An error before the first
        event comes out as usual (JSON with its HTTP status). If the page
        disconnects, the send continues and is saved just like without
        streaming. `call(on_event)` runs the send in the service."""
        if not self._wants_live():
            return self._json(200, call(None))
        call(LiveStreamWriter(self).event)

    # ------------------------------------------------------------------
    # DELETE
    # ------------------------------------------------------------------

    def do_DELETE(self):
        try:
            self._handle_delete()
        except AppError as error:
            self._app_error(error)
        except Exception:
            self._error(400, ErrorCode.INTERNAL_ERROR, "internal error")

    def _handle_delete(self):
        if not self._valid_host():
            return self._error(403, ErrorCode.HOST_NOT_ALLOWED, "host not allowed")
        path = urlparse(self.path).path
        if not path.startswith(("/api/chats/", "/api/settings/")):
            return self._not_found()
        if not self._valid_token():
            return self._error(403, ErrorCode.INVALID_TOKEN, "invalid token")
        if path.startswith("/api/settings/"):
            prefix = "/api/settings/key/"
            if not path.startswith(prefix):
                return self._not_found()
            return self._json(200, self.app.delete_key(path[len(prefix):]))
        chat_id, action = self._parts(path)
        if action is not None:
            return self._not_found()
        self._json(200, self.app.delete_chat(chat_id))


def _same(received: str, expected: str) -> bool:
    """Constant-time comparison; an empty or non-ASCII value never matches."""
    if not received or not received.isascii():
        return False
    return secrets.compare_digest(received, expected)


def launch_server(port=None, open_browser: bool = True) -> int:
    """Starts the server on 127.0.0.1.

    Runs check_paths and the chat maintenance (archive and delete; while
    it runs, it repeats when listing chats, at most once an hour); prints
    the launch URL (with its per-start secret) and opens it in the
    browser unless open_browser is False (a failure to open
    is ignored). Returns 1 on invalid configuration or busy port.
    """
    home = default_home()
    config = load_config(home)
    if port is None:
        try:
            port = int(config.get("port"))
        except (TypeError, ValueError):
            port = DEFAULT_PORT
    try:
        check_paths(home, config.get("ai_root"))
    except ChatError as error:
        print("CODEVEIL_HOME error: %s" % error)
        return 1
    store = ChatStore(home)
    archive, delete = maintenance_days(config)
    try:
        store.maintain(archive, delete)
    except (ChatError, OSError):
        pass
    try:
        server = create_server(home, config, port)
    except OSError as error:
        print("port %d is already in use or not available (errno %s); "
              "pick another with --port PORT" % (port, error.errno))
        return 1
    url = server.launch_url()
    print("Open this URL in your browser (valid until the server stops):")
    print(url)
    if open_browser:
        import webbrowser

        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001 - no browser: the printed URL still works
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
