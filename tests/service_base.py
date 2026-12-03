"""Service-level test bases: a temporary CODEVEIL_HOME and a
CodeveilService called directly, the way the desktop app calls it.

ServiceHome has no providers (the configuration of a fresh install);
FakeProviderService adds the fake API key and the local fake provider of
test_api.py. `call` runs one service operation and returns its result,
or {"error": <payload>} when it raises an AppError, checking the status
class of the error (200 means "no error").
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import KEY, FakeProvider, config_for  # noqa: E402

from codeveil.errors import AppError  # noqa: E402
from codeveil.service import CodeveilService  # noqa: E402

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
GOLDEN_REAL_NAMES = ("BookRepository", "BookApi", "searchBooks", "com.shop.books")
GOLDEN_INPUT_DOC = {
    "message": GOLDEN_PROMPT,
    "fragments": GOLDEN_FRAGMENTS,
    "provider": None,
    "model": None,
}


class ServiceCase(unittest.TestCase):
    """Temporary CODEVEIL_HOME; subclasses create self.service."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = self._tmp.name
        self.home = os.path.join(self.base, "home")
        os.makedirs(self.home)
        self.output = ""
        self.responses = ""

    def path(self, *parts) -> str:
        return os.path.join(self.base, *parts)

    def call(self, fn, *args, expected=200):
        """Result of fn(*args), or {"error": payload} for an AppError whose
        status must be `expected`. Output printed meanwhile is collected in
        self.output and every result in self.responses."""
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                result = fn(*args)
        except AppError as error:
            self.output += out.getvalue()
            result = {"error": error.payload()}
            self.responses += json.dumps(result)
            self.assertEqual(error.status, expected, result)
            return result
        self.output += out.getvalue()
        self.responses += json.dumps(result)
        self.assertEqual(expected, 200, result)
        return result

    def create_chat(self, terms=None, **extra):
        data = {"title": "test", "goal": "improve the catalog", "terms": terms or []}
        data.update(extra)
        return self.call(self.service.create_chat, data)

    def chat_file(self, chat_id) -> str:
        return os.path.join(self.home, "chats", chat_id + ".json")

    def read_chat(self, chat_id):
        with open(self.chat_file(chat_id), "r", encoding="utf-8") as handle:
            return json.load(handle)

    def chats_on_disk(self):
        folder = os.path.join(self.home, "chats")
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


class ServiceHome(ServiceCase):
    """A fresh install: no providers, one AI root folder."""

    def setUp(self):
        super().setUp()
        self.ai_root = self.path("ai")
        os.makedirs(self.ai_root)
        self.config = {
            "teams": [],
            "ai_root": self.ai_root,
            "chat_archive_after_days": 7,
            "chat_delete_after_archived_days": 30,
            "providers": [],
            "default_model": None,
        }
        self.service = CodeveilService(self.home, self.config)


class FakeProviderService(ServiceCase):
    """The fake API key and the local fake provider. The automatic title
    is off unless a test class sets auto_title = True: its request runs
    in a thread that could still write while the temporary home is
    removed, so the tests that turn it on wait for the title."""

    auto_title = False

    def setUp(self):
        super().setUp()
        with open(os.path.join(self.home, "api_key_fake.txt"), "w", encoding="utf-8") as handle:
            handle.write(KEY)
        self.fake = FakeProvider()
        self.addCleanup(self.fake.close)
        config = config_for(self.fake)
        config["auto_title"] = self.auto_title
        self.service = CodeveilService(self.home, config)
