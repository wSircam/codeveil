"""Developer tool: renders the desktop app's screens off screen and saves PNGs.

It starts the real app shell (the same DesktopShell as `python -m codeveil`)
with the Qt "offscreen" platform, on a throwaway CODEVEIL_HOME and a throwaway
QSettings, with a local fake provider (no real key, no network). It drives
states through the bridges and appState, grabs the window and writes one PNG
per scene, so a reviewer can look at the UI without driving a real desktop.

    python tools/screenshot_tour.py --out <dir> [--lang en|es] [--theme dark|light]
                                    [--scene name] [--list-scenes]

Without --lang / --theme the full tour runs: every scene in en/dark, plus a
subset in es/light. Files are named <scene>__<lang>-<theme>.png.
This is not part of the shipped package.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

WIDTH, HEIGHT = int(os.environ.get("CODEVEIL_TOUR_WIDTH", "1400")), 900
FAKE_KEY = "sk-fake-screenshot-tour"
SETTINGS_TABS = 7  # upper bound; the real count comes from settings.sections

# Subset rendered in es/light by the default tour.
SUBSET = ("draft_guide", "chat_timeline", "chat_goal", "side_menu_archived", "pr_loading",
          "settings_tab_0", "settings_tab_1", "edit_chat_dialog", "model_selector")

# Responses of the fake provider, in order. Aliases (Cls1, fn1...) are the
# ones the golden fragments get; Cls9 is unknown on purpose (restoration notice).
RESPONSES = [
    {"content": (
        "## Plan\n\nI added a **language** parameter to `fn1` of Cls1 and passed it to the API. "
        "The new name is NEW_language.\n\n- Update the repository\n- Update the API interface\n"
        "- Add a *test*\n\n"
        "File: Cls1.kt\n```kotlin\nclass Cls1(private val prop1: Cls2) {\n"
        "    fun fn1(prop2: String, NEW_language: String): List<Cls3> {\n"
        "        return prop1.fn2(prop2, NEW_language)\n    }\n}\n```\n\nStill need to review fn2."),
     "reasoning": "The user wants a language parameter. It must travel from the repository "
                  "to the API call, so both signatures change.\nI keep the return type."},
    {"content": (
        "Done. The other class Cls9 also needs the same change, and NEW_locale could replace "
        "the old argument.\n\n1. Keep the default as `en`.\n2. Add the query parameter.\n\n"
        "> Note: this changes the public contract.\n"),
     "reasoning": "Checking the callers of the API for the same signature."},
    {"content": "Here is the final shape of the interface:\n\n```kotlin\ninterface Cls2 {\n"
                "    fun fn2(prop1: String, NEW_language: String): List<Cls3>\n}\n```\n"},
]
# New names of several kinds for the Names tab: a class in a new file, a
# function, a property, and one only mentioned in the prose.
NAMES_RESPONSE = {"content": (
    "Here is the filter. NEW_isActive tells whether it applies.\n\n"
    "File: NEW_LanguageFilter.kt\n```kotlin\nclass NEW_LanguageFilter(private val prop1: Cls2) {\n"
    "    val NEW_isActive: Boolean = true\n"
    "    fun NEW_apply(prop2: String): List<Cls3> = prop1.fn2(prop2, NEW_language)\n}\n```\n")}
# A markdown table and two code blocks (one gets folded in its scene).
TABLE_RESPONSE = {"content": (
    "Here is how the three calls compare:\n\n"
    "| Call | Cache | Time (ms) |\n|:-----|:-----:|----------:|\n"
    "| `fn1` | **yes** | 12 |\n| `fn2` | no | 340 |\n| `Cls2.fn2` | no | 355 |\n\n"
    "File: Cls1.kt\n```kotlin\nclass Cls1(private val prop1: Cls2) {\n"
    "    fun fn1(prop2: String): List<Cls3> = prop1.fn2(prop2)\n}\n```\n\n"
    "```kotlin\ninterface Cls2 {\n    fun fn2(prop1: String): List<Cls3>\n}\n```\n")}
# One long code block (sticky header scene).
LONG_CODE_RESPONSE = {"content": (
    "Here is the whole class:\n\nFile: Cls1.kt\n```kotlin\nclass Cls1(private val prop1: Cls2) {\n"
    + "".join("    fun fn1Step%d(prop2: String): List<Cls3> = prop1.fn2(prop2)\n" % n
              for n in range(1, 61))
    + "}\n```\n\nThat is all.")}
SHORT_RESPONSE = {"content": "Understood. I will keep that in mind for the next change to Cls1."}
TITLE_REQUEST_MARK = "Write a short title"  # the system prompt of the automatic title request
LONG_FIRST_MESSAGE = ("Please look at how the search screen handles the empty state and tell me "
                      "whether we should show a retry button there")


class ScriptedProvider:
    """Local OpenAI-compatible HTTP server answering from a queue."""

    def __init__(self):
        self.queue = []
        self.fail_titles = False  # answer automatic title requests with an error
        provider = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length)
                if provider.fail_titles and TITLE_REQUEST_MARK.encode() in body:
                    self.send_response(500)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                item = provider.queue.pop(0) if provider.queue else SHORT_RESPONSE
                message = {"role": "assistant", "content": item["content"]}
                if item.get("reasoning"):
                    message["reasoning_content"] = item["reasoning"]
                usage = {"prompt_tokens": len(body) // 4,
                         "completion_tokens": len(item["content"]) // 4}
                body = json.dumps({"choices": [{"message": message}],
                                   "usage": usage}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        class Server(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, request, client_address):
                return

        self.server = Server(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02},
                         daemon=True).start()
        self.url = "http://127.0.0.1:%d/v1" % self.server.server_address[1]

    def close(self):
        self.server.shutdown()
        self.server.server_close()


GOLDEN_FRAGMENTS = [
    {"filename": "BookRepository.kt", "label": "", "mode": "auto", "code": (
        "package com.shop.books\n\nimport javax.inject.Inject\n\nclass BookRepository @Inject constructor(private val api: BookApi) {\n"
        "    // gets books from the server\n    fun searchBooks(title: String): List<Book> {\n"
        "        return api.search(title)\n    }\n}")},
    {"filename": "BookApi.kt", "label": "", "mode": "auto", "code": (
        "package com.shop.books\n\nimport retrofit2.http.GET\nimport retrofit2.http.Query\n\n"
        "interface BookApi {\n    @GET(\"books/search\")\n"
        "    fun search(@Query(\"title\") title: String): List<Book>\n}")},
]


def seed_home(home: Path, provider_url: str) -> None:
    from codeveil.configuration.settings import _provider_target
    from codeveil.providers import keystore

    home.mkdir(parents=True, exist_ok=True)
    config = {
        "providers": [{
            "name": "fake", "type": "openai", "baseURL": provider_url,
            "models": [{"id": "model-one", "name": "Model one"},
                       {"id": "model-two", "name": "Model two", "reasoning_display": "live"}],
        }],
        "default_model": {"provider": "fake", "model": "model-one"},
        "auto_title": False,
        "timeout": 10,
        # The tour never touches the real system keychain.
        "key_storage": "file",
    }
    (home / "config.json").write_text(json.dumps(config), encoding="utf-8")
    keystore.write(home, config, "fake", FAKE_KEY, _provider_target(config["providers"][0]))


def draft_send_first(service, doc, message):
    return service.draft_send(dict(doc, message=message))


def seed_chats(service, provider: ScriptedProvider) -> dict:
    """Creates the demo chats through the real service. Returns their ids."""
    doc = {"message": "`searchBooks` in BookRepository calls `BookApi.search`. "
                      "I want to add a language parameter that travels to the API.",
           "fragments": GOLDEN_FRAGMENTS, "provider": None, "model": None}
    ids = {}

    provider.queue[:] = [RESPONSES[0]]
    result = service.draft_send(dict(doc))
    ids["main"] = result["chat_id"]
    service.edit_chat(ids["main"], {"title": "Book search language", "goal": ""})
    for message, response in (("Please also check the other callers of the API.", RESPONSES[1]),
                              ("Show me the final interface.", RESPONSES[2])):
        provider.queue[:] = [response]
        service.send(ids["main"], {"message": message, "fragments": [], "provider": None,
                                   "model": None})

    provider.queue[:] = [SHORT_RESPONSE]
    result = service.draft_send(dict(doc, message="Plan the migration of BookApi to the new endpoint."))
    ids["goal"] = result["chat_id"]
    service.edit_chat(ids["goal"], {
        "title": "Endpoint migration",
        "goal": "Migrate every BookApi call to the v2 endpoint without changing the UI."})

    provider.queue[:] = [SHORT_RESPONSE]
    result = service.draft_send(dict(doc, message="Old question about the catalog."))
    ids["archived"] = result["chat_id"]
    service.edit_chat(ids["archived"], {"title": "Old catalog question", "goal": ""})
    service.archive(ids["archived"])

    provider.queue[:] = [RESPONSES[0]]
    result = service.draft_send(dict(doc, message="Add a language filter to the search screen."))
    ids["pending"] = result["chat_id"]
    service.edit_chat(ids["pending"], {"title": "Pending names", "goal": "Name the new members."})
    for message, response in (("Please also check the other callers of the API.", RESPONSES[1]),
                              ("Add the filter class.", NAMES_RESPONSE)):
        provider.queue[:] = [response]
        service.send(ids["pending"], {"message": message, "fragments": [], "provider": None,
                                      "model": None})

    provider.queue[:] = [TABLE_RESPONSE]
    result = draft_send_first(service, doc, "Compare the three calls.")
    ids["table"] = result["chat_id"]
    service.edit_chat(ids["table"], {"title": "Compare calls", "goal": ""})

    provider.queue[:] = [LONG_CODE_RESPONSE]
    result = draft_send_first(service, doc, "Show me the whole class.")
    ids["long"] = result["chat_id"]
    service.edit_chat(ids["long"], {"title": "Whole class", "goal": ""})

    # A title with markup characters: the delete dialog must show it escaped.
    provider.queue[:] = [SHORT_RESPONSE]
    result = service.draft_send(dict(doc, message="Question about markup."))
    ids["tagged"] = result["chat_id"]
    service.edit_chat(ids["tagged"], {"title": "Fix <b>bold</b> & more", "goal": ""})

    # A first message with files (non-zero counts), then one without any.
    provider.queue[:] = [SHORT_RESPONSE]
    result = service.draft_send(dict(doc, message="First, with two files."))
    ids["mixed"] = result["chat_id"]
    service.edit_chat(ids["mixed"], {"title": "Counts and no counts", "goal": ""})
    provider.queue[:] = [SHORT_RESPONSE]
    service.send(ids["mixed"], {"message": "Now a message with no files.", "fragments": [],
                                "provider": None, "model": None})

    # Auto-naming off: the chat keeps the provisional title (shown translated).
    provider.queue[:] = [SHORT_RESPONSE]
    result = service.draft_send(dict(doc, message="A chat that was never named."))
    ids["untitled"] = result["chat_id"]

    # Auto-naming on but failing: the local fallback title (first words, cut).
    provider.queue[:] = [SHORT_RESPONSE]
    provider.fail_titles = True
    service.config["auto_title"] = True
    result = service.draft_send(dict(doc, message=LONG_FIRST_MESSAGE))
    ids["fallback"] = result["chat_id"]
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline and service.chat_title(ids["fallback"]).get("title_auto"):
        time.sleep(0.05)
    service.config["auto_title"] = False
    provider.fail_titles = False
    return ids


class Tour:
    """Owns the app shell and renders scenes into an output directory."""

    def __init__(self, out_dir: Path, work_dir: Path):
        self.out_dir = out_dir
        self.work_dir = work_dir
        self.written = []

    # -- setup / teardown ------------------------------------------------------

    def start(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ["CODEVEIL_HOME"] = str(self.work_dir / "home")
        # The offscreen platform has no font database of its own on Windows:
        # point it at the system fonts, or every glyph renders as a box.
        if sys.platform == "win32":
            os.environ.setdefault("QT_QPA_FONTDIR",
                                  os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts"))
        from PySide6.QtCore import QSettings
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQuickControls2 import QQuickStyle

        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        for scope in (QSettings.Scope.UserScope, QSettings.Scope.SystemScope):
            QSettings.setPath(QSettings.Format.IniFormat, scope, str(self.work_dir / "qsettings"))
        QQuickStyle.setStyle("Basic")
        self.app = QGuiApplication(["screenshot-tour"])

        from codeveil.desktop.app import DesktopShell
        from codeveil.service import start_service

        self.provider = ScriptedProvider()
        seed_home(self.work_dir / "home", self.provider.url)
        # A throwaway home, usually in Temp (rejected for a real home).
        self.service = start_service(self.work_dir / "home", allow_temp=True)
        self.ids = seed_chats(self.service, self.provider)
        self.config_providers = list(self.service.config["providers"])
        self.shell = DesktopShell(language="en", service=self.service)
        if not self.shell.load():
            raise RuntimeError("Main.qml did not load: %s" % "; ".join(self.shell.warnings))
        self.window = self.shell.window
        self.window.setWidth(WIDTH)
        self.window.setHeight(HEIGHT)
        self.bridges = self.shell.bridges
        self.state = self.shell.app_state
        self.events = self.shell.events
        self.pump(800)

    def stop(self) -> None:
        try:
            self.shell.close()
        finally:
            self.provider.close()

    # -- event loop helpers ----------------------------------------------------

    def pump(self, ms: int = 200) -> None:
        end = time.monotonic() + ms / 1000
        while time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.01)

    def wait(self, predicate, timeout_ms: int = 5000) -> bool:
        end = time.monotonic() + timeout_ms / 1000
        while time.monotonic() < end:
            self.app.processEvents()
            if predicate():
                return True
            time.sleep(0.01)
        return False

    def settle(self, ms: int = 500) -> None:
        """Lets async loads and animations finish."""
        self.wait(lambda: not self.bridges["timeline"].loading, 3000)
        self.pump(ms)

    # -- app state helpers -----------------------------------------------------

    def reset(self) -> None:
        """Back to a neutral state: no dialog, closed panel, rail only, providers set."""
        from PySide6.QtCore import QObject

        self.state.closeSettings()
        from PySide6.QtCore import QMetaObject, QObject, Qt

        for obj in self.window.findChildren(QObject):
            if obj.property("opened") is True and obj.metaObject().indexOfMethod("close()") >= 0:
                QMetaObject.invokeMethod(obj, "close", Qt.ConnectionType.DirectConnection)
        self.state.setPanelOpen(False)
        self.state.setContextTab("files")
        self.state.setSideMenuOpen(False)
        self.state.fileWindowSize = [0, 0]
        self.state.fileWindowMaximized = False
        self.set_providers(True)
        self.bridges["composer"].text = ""
        self.bridges["composer"].clearAttachments()
        self.bridges["chats"].archivedExpanded = False
        self.bridges["chats"].openSection("chats")
        self.pump(150)

    def set_providers(self, present: bool) -> None:
        self.service.config["providers"] = list(self.config_providers) if present else []
        self.events.settingsChanged.emit()
        self.bridges["startup"].refresh()
        self.wait(lambda: self.bridges["startup"].needsSetup != present, 3000)
        self.pump(150)

    def open_chat(self, key: str) -> None:
        chat_id = self.ids[key]
        self.bridges["chats"].openChat(chat_id)
        self.wait(lambda: self.bridges["timeline"].model.count > 0, 4000)
        self.settle()

    def find_objects(self, type_name: str) -> list:
        """QML objects whose type name is type_name (QML compiles them to
        <Type>_QMLTYPE_n or <Type>_QML_n subclasses)."""
        from PySide6.QtCore import QObject

        found = []
        for obj in self.window.findChildren(QObject):
            name = obj.metaObject().className()
            if name.split("_QML")[0] == type_name:
                found.append(obj)
        return found

    def find_item(self, object_name: str):
        """First visual item with that objectName (walks childItems: popups
        and attached content are not QObject children of the window)."""
        root = self.window.contentItem()
        while root.parentItem() is not None:
            root = root.parentItem()
        stack = [root]
        while stack:
            item = stack.pop()
            if item.objectName() == object_name:
                return item
            stack.extend(item.childItems())
        raise RuntimeError("item %s not found" % object_name)

    def call(self, obj, method: str, *args) -> None:
        from PySide6.QtCore import Q_ARG, QMetaObject, Qt

        arguments = [Q_ARG("QVariant", value) for value in args]
        QMetaObject.invokeMethod(obj, method, Qt.ConnectionType.DirectConnection, *arguments)

    # -- grabbing --------------------------------------------------------------

    def grab(self, scene: str, lang: str, theme: str) -> None:
        self.pump(350)
        image = self.window.grabWindow()
        path = self.out_dir / ("%s__%s-%s.png" % (scene, lang, theme))
        if image.isNull() or not image.save(str(path)):
            raise RuntimeError("could not save %s" % path)
        self.written.append(path)

    # -- scenes ----------------------------------------------------------------

    def scene_draft_guide(self):
        self.bridges["chats"].newChat()
        self.settle()

    def scene_startup_blocked(self):
        self.set_providers(False)
        self.bridges["chats"].newChat()
        self.settle()

    def scene_blocked_with_history(self):
        self.open_chat("main")
        self.set_providers(False)
        self.settle()

    def scene_chat_timeline(self):
        self.state.setSideMenuOpen(False)
        self.open_chat("main")

    def scene_chat_goal(self):
        self.open_chat("goal")

    def scene_side_menu_archived(self):
        self.state.setSideMenuOpen(True)
        self.open_chat("main")
        self.bridges["chats"].archivedExpanded = True
        self.settle(600)

    def scene_side_menu_chats(self):
        self.state.setSideMenuOpen(True)
        self.open_chat("main")
        self.bridges["chats"].openSection("chats")
        self.settle(600)

    def scene_side_menu_status(self):
        """Chat rows: a pulsing dot while a send runs, a still one for an unread answer."""
        self.state.setSideMenuOpen(True)
        self.open_chat("main")
        self.settle(300)
        events = self.bridges["chats"].ctx.events
        events.sendStarted.emit(self.ids["pending"])
        events.sendStarted.emit(self.ids["table"])
        events.sendFinished.emit(self.ids["table"], {"ok": True})
        self.settle(600)

    def scene_send_stages(self):
        """A send in progress: the stage and the seconds since Enter under
        the message, the text arriving live; earlier answers note their time."""
        self.state.setSideMenuOpen(False)
        self.open_chat("main")
        events = self.bridges["chats"].ctx.events
        chat_id = self.ids["main"]
        events.sendStarted.emit(chat_id)
        events.sendStartedWithText.emit(chat_id, "Why is the list empty?", [])
        model = self.bridges["timeline"].model
        model.update("pending", startedMs=time.time() * 1000.0 - 23000)
        events.liveEvent.emit(chat_id, "stage", {"stage": "thinking"})
        events.liveEvent.emit(chat_id, "stage", {"stage": "writing"})
        events.liveEvent.emit(chat_id, "text", {"full": "The filter drops every pet because"})
        self.settle(1300)

    def scene_sticky_code(self):
        """A long code block scrolled half way: its header stays at the top."""
        self.open_chat("long")
        self.state.setSideMenuOpen(False)
        self.settle(600)

        def walk(item):
            for child in item.childItems():
                yield child
                yield from walk(child)

        timeline = self.find_item("timeline")
        flick = next(i for i in walk(timeline) if i.property("contentY") is not None
                     and i.property("flicking") is not None)
        flick.setProperty("follow", False)
        flick.setProperty("contentY", (flick.property("contentHeight") - flick.property("height")) * 0.45)
        self.settle(500)

    def scene_names_tab(self):
        """Context panel, Names tab: pending NEW_ names grouped by file."""
        self.open_chat("pending")
        self.state.showContext("names")
        self.settle(700)

    def scene_libraries_panel(self):
        """Context panel, Files tab: a file to send imports Retrofit and
        declares its own Call; the Libraries card shows the clash."""
        composer = self.bridges["composer"]
        code = ("package com.shop.phone\n\nimport retrofit2.http.GET\nimport okhttp3.OkHttpClient\n\n"
                "class Call(val number: String) {\n"
                "    fun dial(): Boolean = number.isNotEmpty()\n"
                "    fun execute(): Boolean = dial()\n"
                "    fun enqueue(): Boolean = dial()\n"
                "    fun cancel() {}\n}\n")
        composer.saveSnippet(-1, "Call", "kotlin", "", True, code, "", "")
        composer.setLibrary("gson", True)
        self.state.showContext("files")
        self.settle(700)

    def scene_libraries_other(self):
        """Libraries card with "Other libraries" open and one of them just
        turned on: it stays in its place until the next send."""
        self.scene_libraries_panel()
        self.find_item("contextLibrariesOther").setProperty("open", True)
        self.bridges["composer"].setLibrary("timber", True)
        self.settle(700)

    def scene_names_info(self):
        """Names tab with the info balloon open."""
        self.scene_names_tab()
        from PySide6.QtCore import QObject

        button = self.find_item("namesInfo")
        for child in button.findChildren(QObject):
            if child.objectName() == "namesBalloon":
                self.call(child, "open")
        self.settle(500)

    def scene_md_table(self):
        """A response with a markdown table and code blocks, the first folded."""
        self.open_chat("table")
        self.settle(500)
        folds = []
        root = self.window.contentItem()
        stack = [root]
        while stack:
            item = stack.pop()
            if item.objectName() == "codeFold":
                folds.append(item)
            stack.extend(item.childItems())
        if folds:
            min(folds, key=lambda b: b.mapToScene(b.position()).y()).clicked.emit()
        self.settle(700)

    def scene_edit_message(self):
        """Editing the second message: it is in the box, what follows is dimmed."""
        self.open_chat("main")
        self.settle(400)
        self.bridges["composer"].startEdit(3)
        self.wait(lambda: self.bridges["composer"].editingTurn == 3, 5000)
        self.settle(700)

    def scene_fork_message(self):
        """Fork from the second message: a draft with the earlier history."""
        self.open_chat("main")
        self.settle(400)
        self.bridges["composer"].startFork(3)
        self.wait(lambda: self.bridges["composer"].forkTitle != "", 5000)
        self.settle(900)

    def scene_usage(self):
        """The usage section: tokens per model from the usage log."""
        self.open_chat("main")
        self.find_item("usageNav").clicked.emit()
        self.settle(900)

    def seed_usage(self):
        """Usage log with many models over a few months (scenes usage_*)."""
        import random
        from datetime import datetime, timedelta, timezone

        log = self.service.usage
        log.entries()  # seeds the log from the tour chats first
        models = [("gateway", "fast-model-5"), ("gateway", "big-model-5"), ("openai", "gpt-5.2"),
                  ("openai", "gpt-5.2-mini"), ("anthropic", "claude-sonnet-5-5"),
                  ("anthropic", "claude-haiku-5-5"), ("openrouter", "deepseek-v4"),
                  ("openrouter", "qwen-4-coder"), ("local", "llama-5-8b")]
        rng = random.Random(7)
        now = datetime(2026, 12, 12, 18, 0, tzinfo=timezone.utc)
        entries = []
        for n in range(320):
            provider, model = models[min(len(models) - 1, int(rng.expovariate(0.45)))]
            at = now - timedelta(hours=rng.uniform(0, 24 * 95))
            entries.append({"at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), "provider": provider,
                            "model": model, "kind": "send",
                            "input": rng.randint(800, 24000), "output": rng.randint(80, 3000)})
        log._append_locked(entries)

    def scene_usage_models(self):
        """Usage section with many models."""
        self.seed_usage()
        self.open_chat("main")
        self.find_item("usageNav").clicked.emit()
        self.settle(900)

    def scene_usage_days(self):
        """Usage section, per-day view."""
        self.seed_usage()
        self.open_chat("main")
        self.find_item("usageNav").clicked.emit()
        self.settle(900)
        self.find_objects("UsageDialog")[0].setProperty("mode", "day")
        self.settle(500)

    def scene_usage_months(self):
        """Usage section, per-month view."""
        self.seed_usage()
        self.open_chat("main")
        self.find_item("usageNav").clicked.emit()
        self.settle(900)
        self.find_objects("UsageDialog")[0].setProperty("mode", "month")
        self.settle(500)

    def scene_review_last_sent(self):
        """Review tab with the last message as sent and the full prompt button."""
        self.open_chat("main")
        self.state.showContext("review")
        self.settle(800)

    def scene_review_prompt(self):
        """The full prompt dialog of the last send."""
        self.scene_review_last_sent()
        self.find_item("showPromptButton").clicked.emit()
        self.settle(600)

    def scene_right_panel_preview(self):
        self.open_chat("main")
        composer = self.bridges["composer"]
        composer.text = "Now rename `searchBooks` and keep the old name working."
        self.pump(200)
        composer.review()
        self.wait(lambda: self.bridges["review"].previewVisible, 5000)
        self.state.setPanelOpen(True)
        self.settle(700)

    def scene_right_panel_leaks(self):
        from codeveil.errors import LEAKS_ERROR
        self.open_chat("main")
        content = ("Why does this crash?\n\nFile: Cls1.kt\n```kotlin\nclass Cls1 {\n"
                   "    fun fn1() = BookVault.open(\"ops@acme-books.com\")\n"
                   "    // ask BookVault support\n}\n```")
        self.bridges["review"].showPreview({
            "chat_id": self.ids["main"],
            "ok": False,
            "markdown": content,
            "system": "You are reviewing obfuscated code.",
            "messages": [{"role": "user", "content": content}],
            "report": {"errors": ["leak: original name in the output", "leak: email in the output"],
                       "counts": {"Cls": 1, "fn": 1}},
            "leaks": [{"kind": "name", "value": "BookVault"},
                      {"kind": "email", "value": "ops@acme-books.com"}],
            "error": LEAKS_ERROR,
            "blocking": False,
        })
        self.state.setPanelOpen(True)

    def scene_context_files(self):
        """Context panel, Files tab: attachments to send and fragments sent."""
        self.open_chat("main")
        composer = self.bridges["composer"]
        for name, code in (("BookRepository", "class BookRepository"),
                           ("SearchViewModel", "class SearchViewModel"),
                           ("activity_search", "<LinearLayout/>")):
            language = "xml" if code.startswith("<") else "kotlin"
            composer.saveSnippet(-1, name, language, "", True, code, "", "")
        # Grouped by kind: a file picked from disk, two from a folder and a
        # pull request pair.
        from codeveil.desktop.bridge.composer import pr_fragments

        def picked(label, filename, code, source):
            return {"filename": filename, "label": label, "code": code, "mode": "auto",
                    "full": code, "from": None, "to": None, "variant": "",
                    "variant_auto": True, "source": source}

        composer._fragments.append(picked("", "BookApi.kt", "interface BookApi", "/src/BookApi.kt"))
        for name in ("SearchScreen.kt", "SearchState.kt"):
            composer._fragments.append(picked("search/ui", name, "class X", "/src/search/ui/" + name))
        composer._fragments.extend(pr_fragments([
            {"filename": "BookCache.kt", "label": "base/core/cache", "code": "class BookCache"},
            {"filename": "BookCache.kt", "label": "head/core/cache", "code": "class BookCache"}]))
        composer._refresh_chips()
        self.settle(700)

    def scene_composer_narrow(self):
        """Narrowest composer: side menu and Context panel open at once."""
        self.open_chat("main")
        self.state.setSideMenuOpen(True)
        self.state.setPanelOpen(True)
        self.settle(700)

    def scene_name_suggestions(self):
        """Code name suggestions above the caret while typing."""
        from PySide6.QtCore import Q_ARG, QMetaObject, Qt

        self.open_chat("main")
        composer = self.bridges["composer"]
        code = ("class ServiceDeskAPI {\n"
                "    fun retrieveDeskInfo(id: String): String = id\n"
                "    fun retrieveDeskOwner(id: String): String = id\n}\n")
        composer.saveSnippet(-1, "ServiceDeskAPI", "kotlin", "", True, code, "", "")
        field = self.find_item("messageField")
        field.forceActiveFocus()
        self.window.requestActivate()
        self.pump(200)
        QMetaObject.invokeMethod(field, "insert", Qt.ConnectionType.DirectConnection,
                                 Q_ARG(int, 0), Q_ARG(str, "Why does retrieve desk"))
        self.settle(500)

    def scene_failed_send(self):
        self.open_chat("main")
        chat_id = self.ids["main"]
        self.events.sendStarted.emit(chat_id)
        self.events.sendStartedWithText.emit(
            chat_id, "Please also update the unit tests for the new parameter.", ["BookApiTest.kt"])
        self.pump(200)
        self.events.sendFinished.emit(chat_id, {"ok": False, "error": {
            "code": "provider_error", "message": "Rate limit exceeded, try again later",
            "status": 429}})
        self.settle(600)

    def scene_pr_loading(self):
        """A pull request link being read: box and send buttons locked."""
        self.open_chat("main")
        composer = self.bridges["composer"]
        composer.text = "https://github.com/example/app/pull/42"
        composer._fetching_pr = True  # the state while gh answers
        composer.stateChanged.emit()
        self.settle(400)
        composer._fetching_pr = False

    def scene_pr_skipped_notice(self):
        """Notice of the changed files a pull request review did not send."""
        self.open_chat("main")
        composer = self.bridges["composer"]
        composer._notice = {"key": "prReview.skipped", "params": {
            "count": 2, "files": "scripts/deploy.py, docs/logo.png"}}
        composer.stateChanged.emit()
        self.settle(400)
        composer._notice = None

    def scene_tokens_popover(self):
        """The tokens popover: input, output and total with bars."""
        from PySide6.QtCore import QObject

        self.open_chat("main")
        button = self.find_objects("TokensButton")[0]
        for child in button.findChildren(QObject):
            if child.metaObject().indexOfMethod("open()") >= 0:
                self.call(child, "open")
        self.settle(900)

    def scene_pr_bubble(self):
        """A pull request review being sent: tag, its link, the user's note
        and one row per file (long paths cut in the middle, sides tagged)."""
        self.open_chat("main")
        labels = ["base/projects/core/books-core-coroutines/src/commonMain/kotlin/org/books/"
                  "core/coroutine/BooksCoroutineScope.kt",
                  "head/projects/core/books-core-coroutines/src/commonMain/kotlin/org/books/"
                  "core/coroutine/BooksCoroutineScope.kt",
                  "head/projects/core/books-core-coroutines/src/commonTest/kotlin/StartJobsTest.kt"]
        self.events.sendStartedWithText.emit(
            self.ids["main"], "Focus on null handling, please",
            {"fragments": labels, "prReview": True,
             "prLink": "https://github.com/example/books-app/pull/42"})
        self.settle(500)

    # -- pull request review: per-file preview, files tab pairs ----------------

    PR_LINK = "https://github.com/example/books-app/pull/42"

    def pr_box(self):
        """The box after a pull request was read: the user's words with the
        link, and the base/head pieces of three changed files."""
        from codeveil.desktop.bridge.composer import pr_fragments

        base = ("//@ai base, lines 1-12\npackage com.books.app.ui;\n\n"
                "import android.os.Bundle;\nimport android.widget.TextView;\n\n"
                "public class SearchActivity extends BaseActivity {\n"
                "    private TextView title;\n"
                "    protected void onCreate(Bundle state) {\n"
                "        super.onCreate(state);\n"
                "        title.setText(\"Search\");\n    }\n"
                "//@ai base, lines 40-42\n"
                "    protected void onStop() {\n        super.onStop();\n    }\n")
        head = base.replace("//@ai base, lines 1-12", "//@ai head, lines 1-13").replace(
            "//@ai base, lines 40-42", "//@ai head, lines 41-46").replace(
            "        title.setText(\"Search\");\n",
            "        title.setText(\"Search books\");\n        title.setMaxLines(2);\n").replace(
            "        super.onStop();\n",
            "        super.onStop();\n        title.setText(null);\n"
            "        title.setMaxLines(1);\n        title.clearFocus();\n")
        layout = ('<!--@ai head, lines 1-6 -->\n<LinearLayout '
                  'xmlns:android="http://schemas.android.com/apk/res/android"\n'
                  '    xmlns:app="http://schemas.android.com/apk/res-auto">\n'
                  '    <androidx.appcompat.widget.Toolbar android:id="@+id/toolbar"\n'
                  '        app:title="@string/search" />\n</LinearLayout>\n')
        patch = ("@@ -8,5 +8,6 @@ public class SearchActivity extends BaseActivity {\n"
                 "     private TextView title;\n"
                 "     protected void onCreate(Bundle state) {\n"
                 "         super.onCreate(state);\n"
                 "-        title.setText(\"Search\");\n"
                 "+        title.setText(\"Search books\");\n"
                 "+        title.setMaxLines(2);\n"
                 "     }\n"
                 "@@ -40,3 +41,6 @@ public class SearchActivity extends BaseActivity {\n"
                 "     protected void onStop() {\n"
                 "         super.onStop();\n"
                 "+        title.setText(null);\n"
                 "+        title.setMaxLines(1);\n"
                 "+        title.clearFocus();\n"
                 "     }\n")
        composer = self.bridges["composer"]
        composer._fragments.extend(pr_fragments([
            {"filename": "SearchActivity.java", "label": "base/app/src/main/java/ui", "code": base,
             "patch": patch},
            {"filename": "SearchActivity.java", "label": "head/app/src/main/java/ui", "code": head,
             "patch": patch},
            {"filename": "activity_search.xml", "label": "head/app/src/main/res/layout",
             "code": layout}]))
        from codeveil.desktop.bridge.composer import msg_dict
        from codeveil.ui_logic import compose
        composer._pr_skipped = [dict(item, why=msg_dict(item["why"])) for item in
                                compose.pr_skipped_items([{"path": "app/src/main/java/ui/LegacySearch.java",
                                                           "reason": "removed"}])]
        composer._replace_text("Help me review this PR " + self.PR_LINK)
        composer._refresh_chips()

    def scene_pr_composer_box(self):
        """The box keeps the user's words and the link after reading it."""
        self.open_chat("main")
        self.pr_box()
        self.settle(500)

    def scene_pr_files_pairs(self):
        """Files tab: one row per changed file, with before/after."""
        self.open_chat("main")
        self.pr_box()
        self.state.setContextTab("files")
        self.state.setPanelOpen(True)
        self.settle(600)

    def scene_pr_sent_files(self):
        """Files tab after a pull request was sent: one row per file, a
        modified one with Before and After under it."""
        self.open_chat("main")
        self.pr_box()
        composer = self.bridges["composer"]
        composer.send()
        self.wait(lambda: self.bridges["chats"].current.get("prFiles"), 10000)
        self.state.setContextTab("files")
        self.state.setPanelOpen(True)
        self.settle(700)

    def scene_pr_sent_compare(self, view="changes"):
        """A sent pull request file's window: both sides from the chat,
        Changes first (or How it was sent)."""
        self.scene_pr_sent_files()
        files = self.bridges["chats"].current.get("prFiles") or []
        changed = next(f for f in files if len(f["items"]) > 1)
        ids = {item["side"]: item["blockId"] for item in changed["items"]}
        dialog = self.find_objects("PairCompareDialog")[0]
        self.call(dialog, "showSent", ids.get("base", ""), ids.get("head", ""), view)
        self.wait(lambda: not dialog.property("pairLoading"), 5000)
        self.settle(700)

    def scene_pr_fix_answer(self):
        """After a pull request review: the answer suggests a fix as a code
        block of the fixed After lines, with its Before / After button."""
        self.scene_pr_sent_files()
        chats = self.bridges["chats"]
        files = chats.current.get("prFiles") or []
        changed = next(f for f in files if len(f["items"]) > 1)
        head_id = [i["blockId"] for i in changed["items"] if i["side"] == "head"][-1]
        block = self.service.block(self.ids["main"], head_id)
        sent = block["versions"][-1]["sent"]
        alias = block["alias"]
        piece = sent[sent.index("//@ai head, lines 41-46"):].rstrip("\n").split("\n")
        # The fix: keep the first lines, drop the line that clears the focus.
        fixed = [line for line in piece if "clearFocus" not in line.replace(" ", "")]
        if len(fixed) == len(piece):
            fixed = piece[:-2] + piece[-1:]
        self.provider.queue[:] = [{"content": (
            "**%s**\n\n- Line 44: the text is cleared and set again right away; one call is "
            "enough.\n\nFile: %s\n```java\n%s\n```\n" % (alias, alias, "\n".join(fixed)))}]
        composer = self.bridges["composer"]
        composer.text = "Suggest the fixes as code, please"
        before = self.bridges["timeline"].model.count
        composer.send()
        self.wait(lambda: self.bridges["timeline"].model.count >= before + 2, 10000)
        self.state.setPanelOpen(False)
        self.settle(900)

    def scene_pr_fix_compare(self, view="changes"):
        """The fix's window: the sent After lines next to the fix."""
        self.scene_pr_fix_answer()
        button = self.find_item("codeFixCompare")
        self.call(button, "clicked")
        dialog = self.find_objects("PairCompareDialog")[0]
        self.wait(lambda: dialog.property("opened") and not dialog.property("pairLoading"), 5000)
        dialog.setProperty("view", view)
        self.settle(700)

    def scene_pr_fix_head_only(self):
        """The fix's window when no sent lines match: only the fix."""
        self.scene_pr_fix_compare("head")
        dialog = self.find_objects("PairCompareDialog")[0]
        data = dict(dialog.property("data").toVariant())
        data["base"] = None
        dialog.setProperty("data", data)
        self.settle(700)

    def scene_pr_sent_review(self):
        """Review tab after a pull request was sent: files grouped like the
        Files tab, two lines each."""
        self.scene_pr_sent_files()
        self.state.setContextTab("review")
        self.settle(700)

    def scene_pr_compare(self):
        """A changed file of the pull request, before and after."""
        self.open_chat("main")
        self.pr_box()
        self.state.setContextTab("files")
        self.state.setPanelOpen(True)
        self.settle(400)
        dialog = self.find_objects("PairCompareDialog")[0]
        self.call(dialog, "show", 0, "")
        self.settle(700)

    def scene_pr_compare_split(self):
        """The same file side by side: before left, after right."""
        self.scene_pr_compare()
        dialog = self.find_objects("PairCompareDialog")[0]
        dialog.setProperty("view", "split")
        self.settle(500)

    def scene_block_versions(self, view="code"):
        """A sent snippet's window (Files tab, Already sent): its code with
        syntax colors, or how it was sent."""
        self.open_chat("main")
        self.state.setContextTab("files")
        self.state.setPanelOpen(True)
        self.settle(400)
        chats = self.bridges["chats"]
        self.wait(lambda: chats.current.get("blocks"), 5000)
        block = chats.current["blocks"][0]
        dialog = self.find_objects("BlockVersionsDialog")[0]
        self.call(dialog, "showView", block["blockId"], block["name"], view)
        self.wait(lambda: not dialog.property("loading"), 5000)
        self.settle(700)

    def scene_pr_compare_obf(self, view="changes"):
        """The eye's window switched to Changes (or Side by side): the diff
        of the two obfuscated sides."""
        self.scene_pr_compare_sent()
        dialog = self.find_objects("PairCompareDialog")[0]
        dialog.setProperty("view", view)
        self.settle(500)

    def scene_pr_compare_sent(self):
        """The eye of a Files tab row: the file's window on How it will be
        sent (obfuscated, as the AI gets it)."""
        self.open_chat("main")
        self.pr_box()
        self.state.setContextTab("files")
        self.state.setPanelOpen(True)
        self.settle(400)
        dialog = self.find_objects("PairCompareDialog")[0]
        self.call(dialog, "show", 0, "sent")
        self.wait(lambda: dialog.property("sentSegments") is not None, 5000)
        self.settle(700)

    def scene_snippet_compare(self, view=""):
        """The eye of a typed snippet in the Files tab: its window, real
        code or How it will be sent, like a pull request file."""
        self.open_chat("main")
        composer = self.bridges["composer"]
        code = ("class BookRepository(private val api: BookApi) {\n"
                "    fun shelf(owner: String) = api.booksOf(owner)\n}\n")
        composer.saveSnippet(-1, "BookRepository", "kotlin", "", True, code, "", "")
        self.state.setContextTab("files")
        self.state.setPanelOpen(True)
        self.settle(400)
        dialog = self.find_objects("PairCompareDialog")[0]
        self.call(dialog, "show", 0, view)
        if view == "sent":
            self.wait(lambda: dialog.property("sentSegments") is not None, 5000)
        self.settle(700)

    def scene_file_window_wide(self):
        """The file window dragged wider than its default (size kept)."""
        self.state.fileWindowSize = [1240, 820]
        self.scene_pr_compare_split()

    def scene_pr_preview_files(self):
        """Review tab: the user's words, the review request and one closed
        box per file (alias and real name), from a real preview."""
        self.open_chat("main")
        self.pr_box()
        self.bridges["composer"].review()
        self.wait(lambda: self.bridges["review"].previewVisible, 5000)
        self.state.setPanelOpen(True)
        self.settle(700)

    def scene_pr_preview_focus(self):
        """The eye of a Files tab row: the preview with that file open."""
        self.open_chat("main")
        self.pr_box()
        self.bridges["composer"].reviewFile(2)
        self.wait(lambda: self.bridges["review"].previewVisible, 5000)
        self.state.setPanelOpen(True)
        self.settle(700)

    def scene_pr_preview_changed(self):
        """A modified file's box open: After shown, Before / After / Side by
        side switch above the code."""
        self.open_chat("main")
        self.pr_box()
        self.bridges["composer"].reviewFile(0)
        self.wait(lambda: self.bridges["review"].previewVisible, 5000)
        self.state.setPanelOpen(True)
        self.settle(700)

    def scene_pr_preview_split(self):
        """A modified file's box switched to Side by side."""
        self.scene_pr_preview_changed()
        stack = [self.window.contentItem()]
        while stack:
            box = stack.pop()
            stack.extend(box.childItems())
            if (box.objectName().startswith("segment_file:")
                    and box.property("both") and box.property("open")):
                box.setProperty("pickedView", "split")
        self.settle(500)

    def scene_pr_preview_leak(self):
        """A leak in one file: that box turns red, counts it and opens."""
        from codeveil.errors import LEAKS_ERROR
        self.open_chat("main")
        code1 = "//@ai head, lines 1-3\nclass Cls1 {\n    fun fn1() = 1\n}"
        code2 = ("//@ai head, lines 10-14\nclass Cls2 {\n    fun fn2() = BookVault.open()\n"
                 "    // ask BookVault support\n}")
        request = "Review this pull request. Point out only basic problems."
        layout = [{"kind": "text", "text": "Help me review this PR"},
                  {"kind": "pr", "text": request},
                  {"kind": "file", "alias": "Cls1.kt", "real": "SearchScreen.kt",
                   "label": "head/app/ui", "code": code1, "text": "x"},
                  {"kind": "file", "alias": "Cls2.kt", "real": "BookStore.kt",
                   "label": "head/app/data", "code": code2, "text": "x"}]
        content = "\n\n".join(["Help me review this PR", request, code1, code2])
        self.bridges["review"].showPreview({
            "chat_id": self.ids["main"], "ok": False, "markdown": content,
            "system": "You are reviewing obfuscated code.",
            "messages": [{"role": "user", "content": content}], "layout": layout,
            "report": {"errors": ["leak: original name in the output"], "counts": {"Cls": 2}},
            "leaks": [{"kind": "name", "value": "BookVault"}],
            "error": LEAKS_ERROR, "blocking": False,
        })
        self.state.setPanelOpen(True)
        self.settle(600)

    def scene_snippet_scrollbar(self):
        """A long snippet in its dialog: the scroll bar shows how far it goes."""
        self.open_chat("main")
        code = "\n".join("    val step%d = %d" % (n, n) for n in range(1, 120))
        composer = self.bridges["composer"]
        composer.saveSnippet(-1, "LongSteps", "kotlin", "", True,
                             "class LongSteps {\n" + code + "\n}", "", "")
        composer.openAttachment(0)
        self.settle(700)

    def scene_snippet_colors(self):
        """The snippet dialog paints the code in its language's colors."""
        self.open_chat("main")
        code = ("/* Keeps the shelf in order. */\n"
                "class ShelfSorter(private val limit: Int = 12) {\n"
                "    // Longest titles first\n"
                "    fun sort(books: List<Book>): List<Book> {\n"
                "        val picked = books.filter { it.pages > 0 }\n"
                "        println(\"sorting ${picked.size} books\")\n"
                "        return picked.sortedByDescending { it.title.length }.take(limit)\n"
                "    }\n"
                "}\n")
        composer = self.bridges["composer"]
        composer.saveSnippet(-1, "ShelfSorter", "kotlin", "", True, code, "", "")
        composer.openAttachment(0)
        self.settle(900)

    def settings_scene(self, tab: int):
        def scene():
            self.open_chat("main")
            self.state.openSettings(tab)
            self.settle(700)
        return scene

    def scene_provider_open(self):
        """Settings > Providers with the provider card open (its blocks)."""
        self.open_chat("main")
        self.state.openSettings(0)
        self.settle(600)
        pages = self.find_objects("ProvidersPage")
        if not pages:
            raise RuntimeError("ProvidersPage not found")
        pages[0].setProperty("openName", "fake")
        self.settle(700)

    def scene_provider_models(self):
        """The open provider scrolled down: its models and the connection test."""
        self.scene_provider_open()
        pages = self.find_objects("ProvidersPage")
        if not pages:
            raise RuntimeError("ProvidersPage not found")
        flick = pages[0].property("contentItem")
        flick.setProperty("contentY", max(0.0, flick.property("contentHeight") - flick.property("height")))
        self.settle(500)

    def scene_provider_edit(self):
        """The Connection block of the open provider in edit mode."""
        self.scene_provider_open()
        cards = []
        stack = [self.window.contentItem()]
        while stack:
            item = stack.pop()
            if item.metaObject().className().split("_QML")[0] == "ProviderCard":
                cards.append(item)
            stack.extend(item.childItems())
        if not cards:
            raise RuntimeError("ProviderCard not found")
        cards[0].setProperty("fieldsShown", True)
        self.settle(500)

    def scene_edit_chat_dialog(self):
        self.open_chat("goal")
        dialogs = self.find_objects("EditChatDialog")
        if not dialogs:
            raise RuntimeError("EditChatDialog not found")
        self.call(dialogs[0], "show", self.ids["goal"])
        self.settle(700)

    def scene_new_chat_sidebar(self):
        """A chat that was never named: sidebar row and header show the translated default."""
        self.open_chat("untitled")
        self.bridges["chats"].showList()
        self.state.setSideMenuOpen(True)
        self.settle(600)

    def scene_composer_theme(self):
        """Composer placeholder (UI font, short) and the theme button label in the open side menu."""
        self.bridges["chats"].newChat()
        self.state.setSideMenuOpen(True)
        self.settle(600)

    def scene_fallback_title(self):
        """First message used as the title when auto-naming fails: first words, then an ellipsis."""
        self.open_chat("fallback")
        self.bridges["chats"].showList()
        self.state.setSideMenuOpen(True)
        self.settle(600)

    def scene_delete_chat_dialog(self):
        self.open_chat("tagged")
        self.state.setSideMenuOpen(True)
        dialogs = self.find_objects("DeleteChatDialog")
        if not dialogs:
            raise RuntimeError("DeleteChatDialog not found")
        self.call(dialogs[0], "show", self.ids["tagged"], "Fix <b>bold</b> & more")
        self.settle(700)

    def scene_chat_title_editing(self):
        self.open_chat("main")
        bars = self.find_objects("TopBar")
        if not bars:
            raise RuntimeError("TopBar not found")
        self.call(bars[0], "startRename")
        self.settle(500)

    def scene_zero_count_message(self):
        """Messages without files show no "0 new, 0 updated" line; the first one (with files) does."""
        self.state.setSideMenuOpen(False)
        self.open_chat("mixed")

    def scene_theme_auto(self):
        self.state.setTheme("system")
        self.state.setSideMenuOpen(True)
        self.bridges["chats"].newChat()
        self.settle(600)

    def scene_network_preview(self):
        self.open_chat("main")
        composer = self.bridges["composer"]
        composer.text = ("Why does this fail? It calls https://api.acme-bank.com/v1. "
                         "Mail ops@acme.com from 10.0.0.1 via db.acme.net")
        self.pump(200)
        composer.review()
        self.wait(lambda: self.bridges["review"].previewVisible, 5000)
        self.state.setPanelOpen(True)
        self.settle(700)

    def scene_model_selector(self):
        self.open_chat("main")
        combo = None
        for candidate in self.find_objects("AppCombo"):
            if "Model one" in (candidate.property("currentText") or "") and candidate.property("visible"):
                combo = candidate
                break
        if combo is None:
            raise RuntimeError("model combo not found")
        from PySide6.QtCore import QMetaObject, Qt

        from shiboken6 import Shiboken

        target = Shiboken.getCppPointer(combo)[0]
        popups = [p for p in self.find_objects("Popup")
                  if p.parent() is not None and Shiboken.getCppPointer(p.parent())[0] == target]
        if not popups:
            raise RuntimeError("model combo popup not found")
        QMetaObject.invokeMethod(popups[0], "open", Qt.ConnectionType.DirectConnection)
        self.settle(600)

    def scenes(self) -> dict:
        scenes = {
            "draft_guide": self.scene_draft_guide,
            "startup_blocked": self.scene_startup_blocked,
            "blocked_with_history": self.scene_blocked_with_history,
            "chat_timeline": self.scene_chat_timeline,
            "chat_goal": self.scene_chat_goal,
            "side_menu_archived": self.scene_side_menu_archived,
            "side_menu_status": self.scene_side_menu_status,
            "send_stages": self.scene_send_stages,
            "usage_models": self.scene_usage_models,
            "sticky_code": self.scene_sticky_code,
            "usage_days": self.scene_usage_days,
            "usage_months": self.scene_usage_months,
            "side_menu_chats": self.scene_side_menu_chats,
            "right_panel_preview": self.scene_right_panel_preview,
            "right_panel_leaks": self.scene_right_panel_leaks,
            "context_files": self.scene_context_files,
            "names_tab": self.scene_names_tab,
            "libraries_panel": self.scene_libraries_panel,
            "libraries_other": self.scene_libraries_other,
            "md_table": self.scene_md_table,
            "edit_message": self.scene_edit_message,
            "usage": self.scene_usage,
            "fork_message": self.scene_fork_message,
            "review_last_sent": self.scene_review_last_sent,
            "review_prompt": self.scene_review_prompt,
            "names_info": self.scene_names_info,
            "name_suggestions": self.scene_name_suggestions,
            "failed_send": self.scene_failed_send,
            "pr_loading": self.scene_pr_loading,
            "pr_skipped_notice": self.scene_pr_skipped_notice,
            "pr_bubble": self.scene_pr_bubble,
            "pr_composer_box": self.scene_pr_composer_box,
            "pr_files_pairs": self.scene_pr_files_pairs,
            "pr_sent_files": self.scene_pr_sent_files,
            "pr_sent_compare": self.scene_pr_sent_compare,
            "block_versions": lambda: self.scene_block_versions("code"),
            "block_versions_sent": lambda: self.scene_block_versions("sent"),
            "pr_compare_obf": lambda: self.scene_pr_compare_obf("changes"),
            "pr_compare_obf_split": lambda: self.scene_pr_compare_obf("split"),
            "pr_sent_compare_sent": lambda: self.scene_pr_sent_compare("sent"),
            "pr_sent_review": self.scene_pr_sent_review,
            "pr_compare": self.scene_pr_compare,
            "pr_compare_split": self.scene_pr_compare_split,
            "pr_compare_sent": self.scene_pr_compare_sent,
            "snippet_compare": self.scene_snippet_compare,
            "file_window_wide": self.scene_file_window_wide,
            "snippet_compare_sent": lambda: self.scene_snippet_compare("sent"),
            "pr_preview_files": self.scene_pr_preview_files,
            "pr_preview_focus": self.scene_pr_preview_focus,
            "pr_preview_changed": self.scene_pr_preview_changed,
            "pr_preview_split": self.scene_pr_preview_split,
            "pr_preview_leak": self.scene_pr_preview_leak,
            "pr_fix_head_only": self.scene_pr_fix_head_only,
            "snippet_scrollbar": self.scene_snippet_scrollbar,
            "snippet_colors": self.scene_snippet_colors,
            "pr_fix_answer": self.scene_pr_fix_answer,
            "pr_fix_compare": self.scene_pr_fix_compare,
            "pr_fix_split": lambda: self.scene_pr_fix_compare("split"),
        }
        count = len(self.bridges["settings"].sections) or SETTINGS_TABS
        for tab in range(count):
            scenes["settings_tab_%d" % tab] = self.settings_scene(tab)
        scenes["zero_count_message"] = self.scene_zero_count_message
        scenes["theme_auto"] = self.scene_theme_auto
        scenes["network_preview"] = self.scene_network_preview
        scenes["new_chat_sidebar"] = self.scene_new_chat_sidebar
        scenes["composer_theme"] = self.scene_composer_theme
        scenes["fallback_title"] = self.scene_fallback_title
        scenes["delete_chat_dialog"] = self.scene_delete_chat_dialog
        scenes["chat_title_editing"] = self.scene_chat_title_editing
        scenes["edit_chat_dialog"] = self.scene_edit_chat_dialog
        scenes["provider_open"] = self.scene_provider_open
        scenes["provider_models"] = self.scene_provider_models
        scenes["provider_edit"] = self.scene_provider_edit
        scenes["model_selector"] = self.scene_model_selector
        scenes["tokens_popover"] = self.scene_tokens_popover
        scenes["composer_narrow"] = self.scene_composer_narrow
        return scenes

    def render(self, names, lang: str, theme: str) -> None:
        self.state.setLanguage(lang)
        self.state.setTheme(theme)
        self.pump(300)
        scenes = self.scenes()
        for name in names:
            self.reset()
            try:
                scenes[name]()
                self.grab(name, lang, theme)
                self.state.setTheme(theme)  # a scene may change it (theme_auto)
            except Exception as error:  # keep going: one broken scene must not hide the rest
                print("scene %s (%s/%s) failed: %s" % (name, lang, theme, error), file=sys.stderr)
        self.reset()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Render the desktop app's screens to PNG files.")
    parser.add_argument("--out", help="output directory (default: a new folder in the system temp)")
    parser.add_argument("--lang", choices=("en", "es"))
    parser.add_argument("--theme", choices=("dark", "light"))
    parser.add_argument("--scene", action="append", help="scene name (repeatable); default: all")
    parser.add_argument("--list-scenes", action="store_true")
    args = parser.parse_args(argv)

    out_dir = Path(args.out) if args.out else Path(tempfile.mkdtemp(prefix="codeveil-shots-"))
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="codeveil-tour-") as work:
        tour = Tour(out_dir, Path(work))
        tour.start()
        try:
            every = list(tour.scenes())
            if args.list_scenes:
                print("\n".join(every))
                return 0
            names = args.scene or every
            unknown = [name for name in names if name not in every]
            if unknown:
                print("unknown scene(s): %s (see --list-scenes)" % ", ".join(unknown),
                      file=sys.stderr)
                return 2
            if args.lang or args.theme:
                runs = [(names, args.lang or "en", args.theme or "dark")]
            else:
                subset = [name for name in names if name in SUBSET]
                runs = [(names, "en", "dark"), (names, "en", "light"), (subset, "es", "light"),
                        (subset, "es", "dark")]
            for scene_names, lang, theme in runs:
                tour.render(scene_names, lang, theme)
        finally:
            tour.stop()
    for path in tour.written:
        print(path)
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)  # no lingering Qt/threads: the tool must end by itself
