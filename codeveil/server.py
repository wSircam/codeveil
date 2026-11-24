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
"""

from __future__ import annotations

import json
import os
import re
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import languages, settings_key
from .languages import profiles
from .api import preview_turn_api, send_turn_api
from .errors import AppError, ErrorCode, error_payload
from .folder_mode import Fragment, collect_changes, preview_turn, send_turn
from .naming import name_new
from .chats import (
    CHAT_ID_RE,
    NEW_CHAT_TITLE,
    ChatError,
    ChatStore,
    archived_error,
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
from .auto_title import AutoTitle
from .views import (
    api_preview_view,
    api_result_view,
    block_view,
    chat_view,
    collect_view,
    config_view,
    preview_view,
    send_result_view,
)

WEB_DIR = Path(__file__).resolve().parent / "web"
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
# UI languages: one dictionary per file in web/i18n/ (see README,
# "Translating the UI"). Adding a language = adding its file here and its
# <script> tag in index.html.
LOCALE_FILES = ("i18n/en.js", "i18n/es.js")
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
    "rebuild.js": JS_TYPE,
    "blocks.js": JS_TYPE,
    "startup.js": JS_TYPE,
    "settings_nav.js": JS_TYPE,
    "settings.js": JS_TYPE,
    "settings_providers.js": JS_TYPE,
    "style.css": "text/css; charset=utf-8",
}
STATIC_FILES.update({name: JS_TYPE for name in LOCALE_FILES})
ACTIONS = (
    "preview",
    "send",
    "collect",
    "rebuild",
    "resolve-new",
    "edit",
    "title",
    "archive",
    "unarchive",
)
# Actions that an archived (read-only) chat rejects with 400.
WRITE_ACTIONS = ("preview", "send", "rebuild")
# Seconds between two chat maintenance runs while the server is running.
MAINTENANCE_INTERVAL = 3600


class InvalidRequest(AppError):
    """Malformed request; `status` is the HTTP status."""

    def __init__(self, status: int, code: str, message: str, params: dict = None):
        super().__init__(code, message, params, status)


class Application:
    """Server state: configuration, chats and per-start secrets.

    All three secrets are new on every start and never persisted:
    `token` goes in the X-Token header of /api/*, `launch_secret` in the
    launch URL (?t=) and `session_secret` in the session cookie that the
    launch URL sets."""

    def __init__(self, home, config: dict, store: ChatStore):
        self.home = str(home)
        self.config = dict(config or {})
        self.store = store
        self.token = secrets.token_urlsafe(32)
        self.launch_secret = secrets.token_urlsafe(32)
        self.session_secret = secrets.token_urlsafe(32)
        self._locks = {}
        self._global_lock = threading.Lock()
        self._maintenance_lock = threading.Lock()
        self._last_maintenance = None
        # Injectable monotonic clock (tests).
        self.clock = time.monotonic

    def maintain(self, force: bool = False) -> dict:
        """Chat maintenance (archive and delete), at most once every
        MAINTENANCE_INTERVAL seconds unless force.
        Returns the result of ChatStore.maintain or None if it did not run."""
        with self._maintenance_lock:
            now = self.clock()
            last = self._last_maintenance
            if not force and last is not None and now - last < MAINTENANCE_INTERVAL:
                return None
            self._last_maintenance = now
            archive, delete = maintenance_days(self.config)
            try:
                return self.store.maintain(archive, delete)
            except (ChatError, OSError):
                return None

    def lock(self, chat_id: str):
        """Per-chat lock: only one api send at a time on the same chat."""
        with self._global_lock:
            return self._locks.setdefault(chat_id, threading.Lock())

    @property
    def workspace_root(self) -> str:
        return str(self.config.get("workspace_root") or "")

    def preloaded_terms(self) -> list:
        """Personal terms from CODEVEIL_HOME/terms.txt."""
        return _read_list(Path(self.home) / "terms.txt")

    def user_names(self) -> list:
        """Personal names from CODEVEIL_HOME/user.txt."""
        return _read_list(Path(self.home) / "user.txt")

    def config_json(self) -> dict:
        """Configuration visible to the page, with the preloaded lists."""
        data = config_view(self.config)
        data["terms_txt"] = self.preloaded_terms()
        data["user_txt"] = self.user_names()
        data["languages"] = languages.for_config()
        data["profiles"] = profiles.for_config()
        data["default_profile"] = profiles.DEFAULT
        for provider in data["providers"]:
            # Only a boolean: the key never leaves (not even part of it).
            provider["key_configured"] = self.key_configured(provider["name"])
        return data

    def key_configured(self, name: str) -> bool:
        """True if there is a key (file or environment variable) for the provider."""
        if not settings_key.NAME_RE.match(name or ""):
            return False
        return settings_key.key_status(self.home, name)["status"] != "not_configured"


def _read_list(path: Path) -> list:
    """Text lines of a local list, without empty ones or comments."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    lines = []
    for line in text.split("\n"):
        line = line.strip()
        if line and not line.startswith("#"):
            lines.append(line)
    return lines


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
    if not config.get("workspace_root"):
        config["workspace_root"] = str(default_workspace_root())
    server = CodeveilServer(
        ("127.0.0.1", int(port if port is not None else 8765)), RequestHandler
    )
    server.app = Application(home, config, ChatStore(home))
    return server


class LiveStreamWriter:
    """NDJSON writer of a live send: headers at the first event, one
    JSON line per event, connection closed at the end (HTTP/1.0, no
    Content-Length). A write failure (page closed) does not cut the send:
    it just stops writing."""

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
            if name not in STATIC_FILES:
                return self._not_found()
            text = (WEB_DIR / name).read_text(encoding="utf-8")
            return self._respond(200, text.encode("utf-8"), STATIC_FILES[name])
        if path.startswith("/api/"):
            if not self._valid_token():
                return self._error(403, ErrorCode.INVALID_TOKEN, "invalid token")
            if path == "/api/config":
                return self._json(200, self.app.config_json())
            if path == "/api/settings":
                return self._json(200, settings_key.view(self.app))
            if path == "/api/chats":
                self.app.maintain()
                return self._json(200, self.app.store.list())
            block = BLOCK_RE.match(path)
            if block is not None:
                validate_id(block.group(1))
                chat = self.app.store.load(block.group(1))
                return self._json(200, block_view(chat, block.group(2)))
            if path.startswith("/api/chats/"):
                chat_id, action = self._parts(path)
                if action == "title":
                    return self._json(200, self._title(chat_id))
                if action is not None:
                    return self._error(
                        405, ErrorCode.METHOD_NOT_ALLOWED, "method not allowed")
                return self._json(200, chat_view(self.app.store.load(chat_id), self.app.config))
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
        if path.startswith("/api/settings"):
            return self._json(*settings_key.handle_post(self.app, path, data))
        if path == "/api/chats":
            return self._create_chat(data)
        draft = DRAFT_RE.match(path)
        if draft is not None:
            return self._draft(draft.group(1), data)
        if path.startswith("/api/chats/"):
            chat_id, action = self._parts(path)
            if action is None:
                return self._not_found()
            return self._chat_action(chat_id, action, data)
        return self._not_found()

    def _new_chat(self, data: dict, mode: str):
        """New chat in memory (not saved). An api chat without a title
        keeps the provisional one and `title_auto` (automatic title on
        the first send, auto_title.py)."""
        terms = data.get("terms")
        if terms is not None and not isinstance(terms, list):
            raise InvalidRequest(400, ErrorCode.INVALID_TERMS, "invalid terms")
        # Unknown profile: ChatError from store.create (400).
        profile = data.get("profile")
        title = str(data.get("title") or "").strip()
        auto = not title and mode == "api"
        chat = self.app.store.create(
            NEW_CHAT_TITLE if auto else title,
            str(data.get("goal") or ""),
            mode,
            [str(t) for t in (terms or [])],
            None if profile is None else str(profile),
        )
        chat.title_auto = auto
        return chat

    def _create_chat(self, data: dict) -> None:
        mode = str(data.get("mode") or "api")
        if mode not in ("folder", "api"):
            raise InvalidRequest(400, ErrorCode.INVALID_CHAT_MODE, "invalid chat mode")
        chat = self._new_chat(data, mode)
        self.app.store.save(chat)
        self._json(200, chat_view(chat, self.app.config))

    def _draft(self, action: str, data: dict) -> None:
        """Preview or send on the page draft chat. The chat is built in
        memory with the profile and the terms of the body (provisional
        and automatic title); Preview never saves it and Send saves it
        only if the send goes well (send_turn_api saves at the end). If it
        fails, nothing is left on disk."""
        data = dict(data)
        data.pop("title", None)
        data.pop("goal", None)
        chat = self._new_chat(data, "api")
        if action == "preview":
            return self._preview(chat, data)
        with self.app.lock(chat.id):
            return self._send(chat, data, "send")

    def _title(self, chat_id: str) -> dict:
        """Minimal view for the automatic title polling."""
        chat = self.app.store.load(chat_id)
        return {"id": chat.id, "title": chat.title, "title_auto": bool(chat.title_auto)}

    def _chat_action(self, chat_id: str, action: str, data: dict) -> None:
        if action == "edit":
            # Under the lock: it does not overwrite a send in progress or
            # the automatic title (auto_title.py), which only writes if
            # title_auto is still set.
            with self.app.lock(chat_id):
                return self._edit(self.app.store.load(chat_id), data)
        if action in ("send", "rebuild", "resolve-new"):
            # An api send takes a while: it is serialized per chat and
            # reloaded inside. Naming a NEW_ changes the map: it also waits
            # for the send in progress so that its save does not overwrite it.
            with self.app.lock(chat_id):
                chat = self.app.store.load(chat_id)
                self._require_active(chat, action)
                if action == "resolve-new":
                    return self._resolve_new(chat, data)
                return self._send(chat, data, action)
        chat = self.app.store.load(chat_id)
        self._require_active(chat, action)
        if action == "preview":
            return self._preview(chat, data)
        if action == "collect":
            return self._collect(chat)
        if action in ("archive", "unarchive"):
            return self._archive(chat, action == "archive")
        return self._not_found()

    def _edit(self, chat, data: dict) -> None:
        """Name and goal. Changing the name by hand cancels the pending
        automatic title."""
        title = str(data.get("title") or "")
        if title != chat.title:
            chat.title_auto = False
        chat.title = title
        chat.goal = str(data.get("goal") or "")
        self.app.store.save(chat)
        return self._json(200, chat_view(chat, self.app.config))

    @staticmethod
    def _require_active(chat, action: str) -> None:
        """An archived chat is read-only: 400 when writing to it."""
        if action in WRITE_ACTIONS and chat.archived:
            raise archived_error()

    def _archive(self, chat, archive: bool) -> None:
        """Archiving does not count as activity; unarchiving does (so
        maintenance does not archive it again right away)."""
        if archive:
            if not chat.archived:
                chat.archive()
                self.app.store.save(chat, touch=False)
        else:
            chat.unarchive()
            self.app.store.save(chat)
        return self._json(
            200, {"ok": True, "status": chat.status, "archived_at": chat.archived_at}
        )

    def _preview(self, chat, data: dict) -> None:
        if chat.mode == "api":
            result = preview_turn_api(
                chat,
                str(data.get("message") or ""),
                self._fragments(data),
                Options(),
                rebuild=bool(data.get("rebuild")),
            )
            return self._json(200, api_preview_view(result))
        result = preview_turn(
            chat,
            str(data.get("message") or ""),
            self._fragments(data),
            Options(),
            self.app.workspace_root,
            config=self.app.config,
        )
        self._json(200, preview_view(result))

    def _send_api(self, chat, data: dict, action: str, on_progress=None):
        """Api send; on the first send of a chat with a pending automatic
        title, it also requests the title in parallel (auto_title.py)."""
        title = None
        if action == "send" and chat.title_auto and not chat.turns:
            title = AutoTitle(self.app.store, self.app.lock(chat.id), chat.id)
        ok = False
        try:
            result = self._send_turn(chat, data, action, on_progress, title)
            ok = result.ok
        finally:
            if title is not None:
                title.finish(ok)
        return result

    def _send_turn(self, chat, data, action, on_progress, title):
        return send_turn_api(
            chat,
            str(data.get("message") or ""),
            self._fragments(data),
            Options(),
            self.app.config,
            self.app.home,
            provider=str(data.get("provider") or "") or None,
            model=str(data.get("model") or "") or None,
            force=bool(data.get("force")),
            rebuild=action == "rebuild",
            store=self.app.store,
            summary=action == "rebuild" and data.get("summary") is True,
            on_progress=on_progress,
            title=title,
        )

    def _wants_live(self) -> bool:
        """?stream=1 on /send or /rebuild: live NDJSON response."""
        return "stream=1" in (urlparse(self.path).query or "").split("&")

    def _send_live(self, chat, data: dict, action: str) -> None:
        """Live api send (application/x-ndjson, one JSON per line):
        reasoning and text events ({"append"} or {"full"}, already
        restored) while the model answers, and at the end done with the
        same JSON that /send returns (result) or error. An error before
        the first event comes out as usual (JSON with its HTTP status). If
        the page disconnects, the send continues and is saved just like
        without streaming.
        """
        stream = LiveStreamWriter(self)
        try:
            result = self._send_api(chat, data, action, on_progress=stream.event)
        except AppError as error:
            if not stream.started:
                raise
            return stream.write({"event": "error", "error": error.payload()})
        except Exception:
            if not stream.started:
                raise
            return stream.write({
                "event": "error",
                "error": error_payload(ErrorCode.INTERNAL_ERROR, "internal error"),
            })
        stream.write({"event": "done", "result": _send_view(chat, result)})

    def _send(self, chat, data: dict, action: str = "send") -> None:
        if chat.mode == "api":
            if self._wants_live():
                return self._send_live(chat, data, action)
            return self._json(200, _send_view(chat, self._send_api(chat, data, action)))
        if action == "rebuild":
            return self._error(
                400, ErrorCode.REBUILD_API_ONLY, "rebuild context only works in api chats")
        result = send_turn(
            chat,
            str(data.get("message") or ""),
            self._fragments(data),
            Options(),
            self.app.workspace_root,
            force=bool(data.get("force")),
            resolutions=data.get("resolutions") or None,
            config=self.app.config,
            store=self.app.store,
        )
        self._json(200, send_result_view(result))

    def _collect(self, chat) -> None:
        if chat.mode != "folder":
            return self._error(
                400, ErrorCode.COLLECT_FOLDER_ONLY, "collect only works in folder mode")
        result = collect_changes(chat, self.app.config, self.app.store)
        self._json(200, collect_view(result))

    def _resolve_new(self, chat, data: dict) -> None:
        """Without real_name: ignore the NEW_ (resolved_new). With real_name:
        name it with its real name in the chat map (naming.py)."""
        name = str(data.get("name") or "").strip()
        if not name or "/" in name or "\\" in name or ".." in name:
            raise InvalidRequest(400, ErrorCode.INVALID_NAME, "invalid name")
        if "real_name" in data:
            real = name_new(chat, name, str(data.get("real_name") or ""))
            self.app.store.save(chat)
            return self._json(200, {"ok": True, "real_name": real})
        if name not in chat.resolved_new:
            chat.resolved_new.append(name)
        self.app.store.save(chat)
        self._json(200, {"ok": True})

    @staticmethod
    def _fragments(data: dict) -> list:
        """Fragment list from the page JSON."""
        fragments = []
        for item in data.get("fragments") or []:
            if not isinstance(item, dict):
                raise InvalidRequest(400, ErrorCode.INVALID_FRAGMENT, "invalid fragment")
            fragments.append(
                Fragment(
                    filename=str(item.get("filename") or ""),
                    code=str(item.get("code") or ""),
                    label=str(item.get("label") or ""),
                    mode=str(item.get("mode") or "auto"),
                )
            )
        return fragments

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
            return self._json(*settings_key.handle_delete(self.app, path))
        chat_id, action = self._parts(path)
        if action is not None:
            return self._not_found()
        warnings = self.app.store.delete(chat_id)
        self._json(200, {"ok": True, "warnings": warnings})


def _same(received: str, expected: str) -> bool:
    """Constant-time comparison; an empty or non-ASCII value never matches."""
    if not received or not received.isascii():
        return False
    return secrets.compare_digest(received, expected)


def _send_view(chat, result) -> dict:
    """Result of an api send with the chat id if it went well (a freshly
    created draft needs it to open)."""
    view = api_result_view(result)
    view["chat_id"] = chat.id if result.ok else None
    return view


def launch_server(port=None, open_browser: bool = False) -> int:
    """Starts the server on 127.0.0.1.

    Runs check_paths and the chat maintenance (archive and delete; while
    it runs, it repeats when listing chats, at most once an hour); prints
    only the launch URL (with its per-start secret) and the workspace_root
    path. Returns 1 on invalid configuration or busy port.
    """
    home = default_home()
    config = load_config(home)
    if port is None:
        try:
            port = int(config.get("port"))
        except (TypeError, ValueError):
            port = DEFAULT_PORT
    workspace_root = str(config.get("workspace_root") or default_workspace_root())
    try:
        warnings = check_paths(home, workspace_root, config.get("ai_root"))
    except ChatError as error:
        print("folder error: %s" % error)
        return 1
    for warning in warnings:
        print(warning)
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
    print("workspace_root: %s" % server.app.config.get("workspace_root"))
    if open_browser:
        import webbrowser

        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
