"""Tests of the server and the page.

The server is started in a thread with port 0 and temporary directories
as CODEVEIL_HOME and workspace_root. The api mode walk-through with a
fake provider is in test_api_server.py.
"""

from __future__ import annotations

import contextlib
import http.client
import io
import json
import os
import tempfile
import threading
import unittest

from codeveil.errors import ErrorCode
from codeveil.server import CSP, WEB_DIR, create_server
from codeveil.template import STARTER_MESSAGE

GOLDEN_PROMPT = (
    "`searchBooks` in BookRepository calls `BookApi.search`. "
    "I want to add a language parameter that travels to the API."
)
GOLDEN_REPO = (
    "package com.shop.books\n\n"
    "import javax.inject.Inject\n\n"
    "class BookRepository @Inject constructor(private val api: BookApi) {\n"
    "    // gets books from the server\n"
    "    fun searchBooks(title: String): List<Book> {\n"
    '        println("hello searching $title")\n'
    "        return api.search(title)\n"
    "    }\n"
    "}"
)
GOLDEN_API = (
    "package com.shop.books\n\n"
    "import retrofit2.http.GET\n"
    "import retrofit2.http.Query\n\n"
    "interface BookApi {\n"
    '    @GET("books/search")\n'
    '    fun search(@Query("title") title: String): List<Book>\n'
    "}"
)
GOLDEN_FRAGMENTS = [
    {"filename": "BookRepository.kt", "label": "", "code": GOLDEN_REPO, "mode": "auto"},
    {"filename": "BookApi.kt", "label": "", "code": GOLDEN_API, "mode": "auto"},
]
REAL_NAMES = ("BookRepository", "BookApi", "searchBooks", "com.shop.books")
INPUT_DOC = {
    "message": GOLDEN_PROMPT,
    "fragments": GOLDEN_FRAGMENTS,
    "provider": None,
    "model": None,
}


class ServerBase(unittest.TestCase):
    """Server in a thread with temporary directories."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = self._tmp.name
        self.home = self.path("home")
        self.ai_root = self.path("ai")
        self.workspace = self.path("ai", "codeveil")
        os.makedirs(self.home)
        os.makedirs(self.ai_root)
        self.config = {
            "teams": [],
            "workspace_root": self.workspace,
            "ai_root": self.ai_root,
            "cli_instructions_filename": None,
            "ignore_files": [],
            "chat_archive_after_days": 7,
            "chat_delete_after_archived_days": 30,
            "default_mode": "folder",
            "port": 8765,
            "providers": [],
            "default_model": None,
        }
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.server = create_server(self.home, self.config, port=0)
        self.output = out.getvalue() + err.getvalue()
        # Short poll_interval: shutdown() waits one polling cycle (0.5 s by default).
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self.thread.start()
        # Cleanups run in reverse order: shutdown first, then close.
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.token = self.server.app.token
        self.port = self.server.server_address[1]

    def path(self, *parts) -> str:
        return os.path.join(self.base, *parts)

    def request(self, method, path, body=None, token=None, host=None, raw=None, cookie=None):
        """HTTP request capturing stdout and stderr."""
        headers = {}
        if cookie is not None:
            headers["Cookie"] = cookie
        data = raw
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif data is None and method in ("POST", "DELETE"):
            data = b""
        if data is not None:
            headers["Content-Length"] = str(len(data))
        if token is not None:
            headers["X-Token"] = token
        if host:
            headers["Host"] = host
        out, err = io.StringIO(), io.StringIO()
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    connection.request(method, path, body=data, headers=headers)
                except (ConnectionResetError, BrokenPipeError):
                    # The server cut while validating (for example 413) without
                    # reading the body; the response is already on its way.
                    pass
                response = connection.getresponse()
                content = response.read()
        finally:
            connection.close()
        self.output += out.getvalue() + err.getvalue()
        return response.status, response.getheaders(), content

    def post(self, path, body=None, token="auto", host=None, raw=None):
        """POST with the server token unless another one is given."""
        used = self.token if token == "auto" else token
        return self.request("POST", path, body=body, token=used, host=host, raw=raw)

    def get(self, path, host=None, token="auto"):
        """GET with the server token unless another one is given."""
        used = self.token if token == "auto" else token
        return self.request("GET", path, token=used, host=host)

    def session_cookie(self) -> str:
        """Cookie header that the launch URL gives the browser."""
        return "codeveil_session_%d=%s" % (self.port, self.server.app.session_secret)

    def page(self, cookie="auto", host=None):
        """GET / as the browser that opened the launch URL (session cookie)."""
        used = self.session_cookie() if cookie == "auto" else cookie
        return self.request("GET", "/", cookie=used, host=host)

    def send_golden(self, chat_id):
        """POST /send with the golden example."""
        return self.post("/api/chats/%s/send" % chat_id, INPUT_DOC)

    def create_chat(self, mode="folder", terms=None):
        status, _, data = self.post(
            "/api/chats",
            body={"title": "test", "goal": "improve the catalog", "mode": mode, "terms": terms or []},
        )
        self.assertEqual(status, 200)
        return json.loads(data)

    def read_chat(self, chat_id):
        path = os.path.join(self.home, "chats", chat_id + ".json")
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)

    def folder_of(self, chat_id) -> str:
        return os.path.join(self.workspace, chat_id)

    def assert_error(self, content, code):
        """The body is {"error": {"code", "message"}} with the given code."""
        error = json.loads(content)["error"]
        self.assertEqual(error["code"], code)
        self.assertTrue(error["message"])
        return error


class TestSecurity(ServerBase):
    """Local binding, static files, host and token."""

    def test_binds_to_127(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_static_files_and_404(self):
        status, headers, body = self.page()
        self.assertEqual(status, 200)
        self.assertIn(self.token, body.decode("utf-8"))
        values = {name.lower(): value for name, value in headers}
        self.assertEqual(values["cache-control"], "no-store")
        self.assertEqual(values["x-content-type-options"], "nosniff")
        self.assertEqual(values["referrer-policy"], "no-referrer")
        self.assertEqual(values["content-security-policy"], CSP)
        self.assertEqual(values["x-frame-options"], "DENY")
        for path in (
            "/static/app.js",
            "/static/core.js",
            "/static/chats.js",
            "/static/snippets.js",
            "/static/preview.js",
            "/static/style.css",
            "/static/i18n/i18n.js",
            "/static/i18n/en.js",
            "/static/i18n/es.js",
        ):
            status, _, _ = self.get(path)
            self.assertEqual(status, 200)
        # Only the whitelist: no other path under web/ (nor outside it).
        for path in ("/static/i18n/", "/static/i18n/../index.html", "/static/i18n/xx.js"):
            status, _, _ = self.get(path)
            self.assertEqual(status, 404, path)
        status, _, body = self.get("/other")
        self.assertEqual(status, 404)
        self.assert_error(body, ErrorCode.ROUTE_NOT_FOUND)

    def test_host_and_token(self):
        status, _, body = self.page(host="evil.com")
        self.assertEqual(status, 403)
        self.assert_error(body, ErrorCode.HOST_NOT_ALLOWED)
        status, _, body = self.request(
            "GET", "/?t=" + self.server.app.launch_secret, host="evil.com")
        self.assertEqual(status, 403)
        self.assert_error(body, ErrorCode.HOST_NOT_ALLOWED)
        status, _, body = self.request("POST", "/api/chats", token=None)
        self.assertEqual(status, 403)
        self.assert_error(body, ErrorCode.INVALID_TOKEN)
        status, _, _ = self.post("/api/chats", {"title": "x"}, token="wrong")
        self.assertEqual(status, 403)


class TestLaunchUrl(ServerBase):
    """The page (and its API token) only reaches the browser that opened
    the launch URL printed in the terminal."""

    def assert_forbidden_page(self, status, headers, body):
        self.assertEqual(status, 403)
        text = body.decode("utf-8")
        self.assertIn("URL printed in the terminal", text)
        app = self.server.app
        for secret in (app.token, app.launch_secret, app.session_secret):
            self.assertNotIn(secret, text)
        values = {name.lower(): value for name, value in headers}
        self.assertNotIn("set-cookie", values)
        self.assertEqual(values["x-frame-options"], "DENY")

    def test_launch_url_shape(self):
        url = self.server.launch_url()
        self.assertEqual(
            url, "http://127.0.0.1:%d/?t=%s" % (self.port, self.server.app.launch_secret))
        app = self.server.app
        self.assertEqual(len({app.token, app.launch_secret, app.session_secret}), 3)
        self.assertGreaterEqual(len(app.launch_secret), 43)

    def test_root_without_secret_is_forbidden(self):
        # A valid Host is not enough: any local client could send it.
        self.assert_forbidden_page(*self.request("GET", "/", host="127.0.0.1"))
        self.assert_forbidden_page(*self.page(cookie=None))
        # The X-Token header does not open the page either.
        self.assert_forbidden_page(*self.request("GET", "/", token=self.token))

    def test_launch_secret_sets_cookie_and_redirects(self):
        status, headers, body = self.request("GET", "/?t=" + self.server.app.launch_secret)
        self.assertEqual(status, 302)
        self.assertNotIn(self.token.encode("utf-8"), body)
        values = {name.lower(): value for name, value in headers}
        self.assertEqual(values["location"], "/")
        self.assertEqual(values["cache-control"], "no-store")
        self.assertEqual(values["x-frame-options"], "DENY")
        cookie = values["set-cookie"]
        parts = [part.strip() for part in cookie.split(";")]
        self.assertEqual(parts[0], self.session_cookie())
        self.assertIn("HttpOnly", parts)
        self.assertIn("SameSite=Strict", parts)
        self.assertIn("Path=/", parts)
        self.assertNotIn("secure", cookie.lower())
        # The cookie opens the page with the API token.
        status, _, body = self.page(cookie=parts[0])
        self.assertEqual(status, 200)
        self.assertIn(self.token, body.decode("utf-8"))

    def test_html_only_with_valid_cookie(self):
        status, _, body = self.page()
        self.assertEqual(status, 200)
        self.assertIn(self.token, body.decode("utf-8"))
        name = "codeveil_session_%d" % self.port
        for cookie in (
            name + "=wrong",
            name + "=",
            name + "=" + self.server.app.launch_secret,
            name + "=" + self.token,
            "codeveil_session_1=" + self.server.app.session_secret,
            "other=1",
            "",
        ):
            self.assert_forbidden_page(*self.page(cookie=cookie))
        # Among other cookies.
        status, _, _ = self.page(cookie="a=1; %s; b=2" % self.session_cookie())
        self.assertEqual(status, 200)

    def test_wrong_launch_secret_is_rejected(self):
        app = self.server.app
        for query in (
            "t=wrong",
            "t=",
            "t",
            "t=" + app.token,
            "t=" + app.session_secret,
            "t=" + app.launch_secret[:-1],
            "t=%C3%B1",
            "t=%s&t=%s" % (app.launch_secret, app.launch_secret),
        ):
            self.assert_forbidden_page(*self.request("GET", "/?" + query))
        # A wrong secret is rejected even with a valid cookie.
        self.assert_forbidden_page(*self.request(
            "GET", "/?t=wrong", cookie=self.session_cookie()))

    def test_security_headers_everywhere(self):
        responses = [
            self.page(),
            self.page(cookie=None),
            self.get("/static/app.js"),
            self.get("/api/config"),
            self.get("/api/config", token="wrong"),
            self.get("/other"),
        ]
        for status, headers, _ in responses:
            values = {name.lower(): value for name, value in headers}
            self.assertEqual(values["x-frame-options"], "DENY", status)
        _, headers, _ = self.page()
        values = {name.lower(): value for name, value in headers}
        csp = values["content-security-policy"]
        for directive in ("default-src 'self'", "frame-ancestors 'none'",
                          "base-uri 'none'", "form-action 'none'"):
            self.assertIn(directive, csp)


class TestExclusiveBind(unittest.TestCase):
    """On Windows a second server cannot share a busy port."""

    @unittest.skipUnless(os.name == "nt", "SO_EXCLUSIVEADDRUSE only exists on Windows")
    def test_second_server_on_same_port_fails(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        config = {"workspace_root": os.path.join(home.name, "work")}
        first = create_server(home.name, config, port=0)
        self.addCleanup(first.server_close)
        self.assertFalse(first.allow_reuse_address)
        with self.assertRaises(OSError):
            second = create_server(home.name, config, port=first.server_address[1])
            second.server_close()

    @unittest.skipIf(os.name == "nt", "POSIX keeps SO_REUSEADDR")
    def test_posix_keeps_reuse_address(self):
        from codeveil.server import CodeveilServer

        self.assertTrue(CodeveilServer.allow_reuse_address)


class TestFolderWalkthrough(ServerBase):
    """Folder mode walk-through, plus the preview."""

    def test_edit_chat(self):
        chat = self.create_chat()
        chat_id = chat["id"]
        status, _, body = self.post(
            "/api/chats/%s/edit" % chat_id,
            {"title": "new title", "goal": "new goal"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["title"], "new title")
        stored = self.read_chat(chat_id)
        self.assertEqual(stored["title"], "new title")
        self.assertEqual(stored["goal"], "new goal")

    def test_folder_walkthrough_with_preview(self):
        chat = self.create_chat()
        chat_id = chat["id"]
        folder = self.folder_of(chat_id)

        # Preview twice: same text and no effects.
        status, _, body = self.post("/api/chats/%s/preview" % chat_id, INPUT_DOC)
        self.assertEqual(status, 200)
        preview = json.loads(body)
        self.assertTrue(preview["ok"])
        self.assertFalse(os.path.isdir(folder))
        snapshot = self.read_chat(chat_id)
        status, _, body = self.post("/api/chats/%s/preview" % chat_id, INPUT_DOC)
        self.assertEqual(status, 200)
        self.assertEqual(preview["markdown"], json.loads(body)["markdown"])
        self.assertEqual(self.read_chat(chat_id), snapshot)

        # Send: the files appear and PROMPT.md matches the preview.
        status, _, data = self.post("/api/chats/%s/send" % chat_id, INPUT_DOC)
        self.assertEqual(status, 200)
        result = json.loads(data)
        self.assertTrue(result["ok"], result)
        self.assertEqual(
            sorted(os.listdir(folder)),
            [".codeveil-chat", "Cls1.kt", "Cls2.kt", "INSTRUCTIONS.md", "PROMPT.md"],
        )
        real_prompt = ""
        with open(os.path.join(folder, "PROMPT.md"), "r", encoding="utf-8") as handle:
            real_prompt = handle.read()
        self.assertEqual(real_prompt, preview["markdown"])
        everything = ""
        for name in sorted(os.listdir(folder)):
            with open(os.path.join(folder, name), "r", encoding="utf-8") as handle:
                everything += handle.read()
        for name in REAL_NAMES:
            self.assertNotIn(name, everything)
            self.assertNotIn(name, preview["markdown"])

        # Chat view: real message and folder mode starter message.
        status, _, body = self.get("/api/chats/" + chat_id)
        view = json.loads(body)
        self.assertEqual(view["starter_message"], STARTER_MESSAGE)
        self.assertEqual(len(view["turns"]), 1)
        self.assertEqual(view["turns"][0]["role"], "message")
        self.assertEqual(view["blocks"][0]["filename_real"], "BookRepository.kt")

        # The AI edits a file and writes RESPONSE.md; collect.
        cls1_path = os.path.join(folder, "Cls1.kt")
        with open(cls1_path, "r", encoding="utf-8") as handle:
            text = handle.read()
        text = text.replace(
            "return prop1.fn2(prop2)", "return prop1.fn2(prop2, NEW_language)"
        )
        with open(cls1_path, "w", encoding="utf-8") as handle:
            handle.write(text)
        with open(os.path.join(folder, "RESPONSE.md"), "w", encoding="utf-8") as handle:
            handle.write("## Notes\n\ndone\n")

        status, _, body = self.post("/api/chats/%s/collect" % chat_id, {})
        self.assertEqual(status, 200)
        collected = json.loads(body)
        changes = {c["name_real"]: c for c in collected["files"]}
        self.assertEqual(changes["BookRepository.kt"]["status"], "modified")
        self.assertIn("BookRepository.kt (before)", changes["BookRepository.kt"]["diff"])
        self.assertIn("NEW_language", changes["BookRepository.kt"]["after_real"])
        self.assertIn("NEW_language", collected["new_names"])
        self.assertNotIn("requests", collected)

        # Second collection: idempotent.
        status, _, body = self.post("/api/chats/%s/collect" % chat_id, {})
        collected2 = json.loads(body)
        statuses = [c["status"] for c in collected2["files"]]
        self.assertTrue(all(s in ("unchanged", "unexpected") for s in statuses))
        self.assertEqual(len(self.read_chat(chat_id)["turns"]), 2)

        # The list does not contain code names.
        status, _, body = self.get("/api/chats")
        self.assertEqual(status, 200)
        listing = json.loads(body)
        self.assertTrue(any(item["id"] == chat_id for item in listing))
        self.assertNotIn("BookRepository", body.decode("utf-8"))

        # No real names in the captured output.
        for name in REAL_NAMES:
            self.assertNotIn(name, self.output)

    def test_delete_with_and_without_marker(self):
        chat = self.create_chat()
        chat_id = chat["id"]
        status, _, data = self.send_golden(chat_id)
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(data)["ok"])
        folder = self.folder_of(chat_id)
        self.assertEqual(
            sorted(os.listdir(folder)),
            [".codeveil-chat", "Cls1.kt", "Cls2.kt", "INSTRUCTIONS.md", "PROMPT.md"],
        )
        # Without a marker: the folder is kept.
        os.remove(os.path.join(folder, ".codeveil-chat"))
        status, _, body = self.request(
            "DELETE", "/api/chats/" + chat_id, token=self.token
        )
        self.assertEqual(status, 200)
        self.assertFalse(os.path.exists(os.path.join(self.home, "chats", chat_id + ".json")))
        self.assertTrue(os.path.isdir(folder))

        # With a marker: the JSON and the folder are deleted.
        chat2 = self.create_chat()
        status, _, data = self.send_golden(chat2["id"])
        self.assertTrue(json.loads(data)["ok"])
        folder2 = self.folder_of(chat2["id"])
        status, _, body = self.request(
            "DELETE", "/api/chats/" + chat2["id"], token=self.token
        )
        self.assertEqual(status, 200)
        self.assertFalse(os.path.exists(os.path.join(self.home, "chats", chat2["id"] + ".json")))
        self.assertFalse(os.path.isdir(folder2))


class TestLimits(ServerBase):
    """Body size, invalid JSON, external URLs and chat ids."""

    def test_large_body_and_invalid_json(self):
        chat = self.create_chat()
        path = "/api/chats/%s/send" % chat["id"]
        status, _, body = self.post(path, raw=b"x" * (5 * 1024 * 1024 + 1))
        self.assertEqual(status, 413)
        self.assert_error(body, ErrorCode.BODY_TOO_LARGE)
        status, _, body = self.post(path, raw=b"{not json")
        self.assertEqual(status, 400)
        self.assert_error(body, ErrorCode.INVALID_JSON)

    def test_web_without_external_urls(self):
        names = (
            "index.html",
            "app.js",
            "core.js",
            "chats.js",
            "snippets.js",
            "preview.js",
            "style.css",
            "i18n/i18n.js",
            "i18n/en.js",
            "i18n/es.js",
        )
        for name in names:
            with open(os.path.join(str(WEB_DIR), name), "r", encoding="utf-8") as handle:
                text = handle.read()
            self.assertNotIn("http://", text)
            self.assertNotIn("https://", text)

    def test_invalid_id(self):
        self.create_chat()
        status, _, body = self.post("/api/chats/invalid/send", {})
        self.assertEqual(status, 400)
        self.assert_error(body, ErrorCode.INVALID_CHAT_ID)
        status, _, _ = self.post("/api/chats/../x/send", {})
        self.assertEqual(status, 400)

    def test_unknown_chat(self):
        status, _, body = self.get("/api/chats/20200101-000000-abcd")
        self.assertEqual(status, 400)
        self.assert_error(body, ErrorCode.CHAT_NOT_FOUND)

    def test_config_and_view(self):
        chat = self.create_chat()
        status, _, body = self.get("/api/config")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["workspace_root"], self.workspace)
        self.assertEqual(data["default_mode"], "folder")
        for key in ("terms_txt", "user_txt", "languages", "profiles", "default_profile",
                    "providers", "default_model", "teams"):
            self.assertIn(key, data)
        status, _, body = self.get("/api/chats/" + chat["id"])
        self.assertEqual(status, 200)
        view = json.loads(body)
        self.assertEqual(view["starter_message"], STARTER_MESSAGE)
        self.assertEqual(view["mode"], "folder")


class TestPreview(ServerBase):
    """Preview: detected terms, invalid id and archived chat."""

    def test_sensitive_term_survives(self):
        chat = self.create_chat(terms=["bankxyz"])
        input_doc = {
            "message": "check the gateway and notify at https://example.com/flow",
            "fragments": GOLDEN_FRAGMENTS,
            "provider": None,
            "model": None,
        }
        status, _, body = self.post("/api/chats/%s/preview" % chat["id"], input_doc)
        self.assertEqual(status, 200)
        preview = json.loads(body)
        self.assertFalse(preview["ok"])
        self.assertTrue(any("URL" in e for e in preview["report"]["errors"]))

    def test_api_mode_preview_without_effects(self):
        chat = self.create_chat(mode="api")
        path = "/api/chats/%s/preview" % chat["id"]
        snapshot = self.read_chat(chat["id"])
        status, _, body = self.post(path, INPUT_DOC)
        self.assertEqual(status, 200)
        preview = json.loads(body)
        self.assertTrue(preview["ok"], preview)
        self.assertEqual([m["role"] for m in preview["messages"]], ["user"])
        self.assertIn("File: Cls1.kt", preview["markdown"])
        for name in REAL_NAMES:
            self.assertNotIn(name, preview["markdown"])
        self.assertEqual(self.read_chat(chat["id"]), snapshot)
        self.assertFalse(os.path.exists(self.workspace))

    def test_api_mode_without_providers(self):
        chat = self.create_chat(mode="api")
        status, _, body = self.send_golden(chat["id"])
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertFalse(data["ok"])
        self.assertEqual(data["error"]["code"], ErrorCode.NO_PROVIDERS)
        self.assertIn("no providers configured", data["error"]["message"])
        self.assertEqual(self.read_chat(chat["id"])["turns"], [])

    def test_new_chat_defaults_to_api(self):
        status, _, body = self.post("/api/chats", {"title": "t", "goal": "g"})
        self.assertEqual(status, 200)
        view = json.loads(body)
        self.assertEqual(view["mode"], "api")
        self.assertEqual(view["starter_message"], "")
        status, _, body = self.post("/api/chats/%s/collect" % view["id"], {})
        self.assertEqual(status, 400)
        self.assert_error(body, ErrorCode.COLLECT_FOLDER_ONLY)

    def test_invalid_mode(self):
        status, _, body = self.post("/api/chats", {"title": "t", "mode": "carpeta"})  # allow-spanish: old value must be rejected
        self.assertEqual(status, 400)
        self.assert_error(body, ErrorCode.INVALID_CHAT_MODE)

    def test_archived_chat_rejects_preview(self):
        chat = self.create_chat()
        status, _, body = self.post("/api/chats/%s/archive" % chat["id"], {})
        self.assertEqual(json.loads(body)["status"], "archived")
        status, _, body = self.post(
            "/api/chats/%s/preview" % chat["id"],
            {"message": "hello", "fragments": []},
        )
        self.assertEqual(status, 400)
        self.assert_error(body, ErrorCode.CHAT_ARCHIVED)


if __name__ == "__main__":
    unittest.main()
