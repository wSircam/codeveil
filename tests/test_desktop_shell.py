"""Desktop shell smoke tests. The whole module skips without PySide6."""

from __future__ import annotations

import os
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    import PySide6  # noqa: F401
except ImportError:  # pragma: no cover - depends on the environment
    raise unittest.SkipTest("PySide6 is not installed")

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from codeveil.desktop.i18n import Translator, available_languages  # noqa: E402
from codeveil.errors import AppError, ErrorCode  # noqa: E402
from codeveil.i18n import load_language  # noqa: E402
from codeveil.i18n.catalog import PLACEHOLDER_RE  # noqa: E402

_APP = None


def gui_app():
    """One QGuiApplication for the whole test process (Qt allows only one)."""
    global _APP
    app = QCoreApplication.instance()
    if app is None:
        from PySide6.QtQuickControls2 import QQuickStyle

        QQuickStyle.setStyle("Basic")
        app = QGuiApplication(["codeveil-tests"])
    _APP = app
    return app


def spin_until(predicate, timeout_ms=5000):
    """Runs the event loop until predicate() is true or the timeout expires."""
    loop = QEventLoop()
    timer = QTimer()
    timer.setInterval(10)
    deadline = QTimer()
    deadline.setSingleShot(True)
    timer.timeout.connect(lambda: loop.quit() if predicate() else None)
    deadline.timeout.connect(loop.quit)
    timer.start()
    deadline.start(timeout_ms)
    loop.exec()
    timer.stop()
    deadline.stop()
    return predicate()


class TestPackageImports(unittest.TestCase):

    def test_every_module_imports(self):
        import importlib

        for name in (
            "app", "appstate", "i18n", "winutil",
            "bridge.tasks", "bridge.chats", "bridge.timeline", "bridge.composer",
            "bridge.review", "bridge.settings", "bridge.startup",
            "models.chat_list", "models.timeline", "models.attachments",
            "models.providers",
        ):
            importlib.import_module("codeveil.desktop." + name)


class TestTasks(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        gui_app()

    def test_result_is_delivered_on_the_gui_thread(self):
        from codeveil.desktop.bridge.tasks import TaskRunner

        runner = TaskRunner()
        seen = {}
        main_thread = threading.get_ident()

        def work():
            seen["worker"] = threading.get_ident()
            return {"answer": 42}

        def on_ok(result):
            seen["ok"] = (threading.get_ident(), result)

        runner.run(work, on_ok, lambda error: seen.setdefault("error", error))
        self.assertTrue(spin_until(lambda: "ok" in seen))
        self.assertNotEqual(seen["worker"], main_thread)
        self.assertEqual(seen["ok"], (main_thread, {"answer": 42}))
        self.assertNotIn("error", seen)

    def test_app_error_keeps_code_message_and_params(self):
        from codeveil.desktop.bridge.tasks import TaskRunner

        runner = TaskRunner()
        seen = {}

        def work():
            raise AppError(ErrorCode.CHAT_NOT_FOUND, "chat not found", {"chat": "c1"})

        def on_error(error):
            seen["thread"] = threading.get_ident()
            seen["error"] = error

        runner.run(work, lambda result: seen.setdefault("ok", result), on_error)
        self.assertTrue(spin_until(lambda: "error" in seen))
        self.assertEqual(seen["thread"], threading.get_ident())
        self.assertEqual(seen["error"], {
            "code": "chat_not_found", "message": "chat not found",
            "params": {"chat": "c1"},
        })
        self.assertNotIn("ok", seen)

    def test_unexpected_exception_becomes_internal_error(self):
        from codeveil.desktop.bridge.tasks import TaskRunner

        runner = TaskRunner()
        seen = {}

        def work():
            raise ValueError("secret detail")

        runner.run(work, None, lambda error: seen.setdefault("error", error))
        self.assertTrue(spin_until(lambda: "error" in seen))
        self.assertEqual(seen["error"]["code"], ErrorCode.INTERNAL_ERROR)
        self.assertEqual(set(seen["error"]), {"code", "message", "params"})
        self.assertNotIn("secret detail", seen["error"]["message"])

    def test_provider_error_message_is_verbatim(self):
        from codeveil.desktop.bridge.tasks import error_dict
        from codeveil.providers.client import ProviderError

        error = ProviderError(ErrorCode.PROVIDER_ERROR, '{"error": "bad key"}',
                              provider_status=401)
        self.assertEqual(error_dict(error), {
            "code": "provider_error", "message": '{"error": "bad key"}',
            "params": {"status": 401},
        })

    def test_events_arrive_in_order_before_the_result(self):
        from codeveil.desktop.bridge.tasks import TaskRunner

        runner = TaskRunner()
        log = []
        main_thread = threading.get_ident()

        def work(on_event):
            on_event("delta", "a")
            on_event("delta", "b")
            return "done"

        runner.run(
            work,
            lambda result: log.append(("ok", result)),
            None,
            on_event=lambda kind, data: log.append((kind, data, threading.get_ident())),
        )
        self.assertTrue(spin_until(lambda: ("ok", "done") in log))
        self.assertEqual(log, [
            ("delta", "a", main_thread), ("delta", "b", main_thread), ("ok", "done"),
        ])


class TestI18n(unittest.TestCase):

    def test_translator_reads_the_shared_catalog(self):
        gui_app()
        translator = Translator("en")
        self.assertEqual(translator.tr("chat.new"), "New chat")
        self.assertEqual(
            translator.tr("desktop.sideMenu.archived", {"count": 3}), "Archived (3)")

    def test_spanish_is_used_when_available(self):
        gui_app()
        translator = Translator("es")
        self.assertEqual(translator.language, "es")
        self.assertEqual(translator.tr("chat.new"), load_language("es").t("chat.new"))
        self.assertNotEqual(translator.tr("chat.new"), "New chat")

    def test_unknown_language_falls_back_to_english(self):
        gui_app()
        translator = Translator("xx")
        self.assertEqual(translator.language, "en")
        self.assertEqual(translator.tr("chat.new"), "New chat")

    def test_unknown_key_and_missing_param_are_left_visible(self):
        gui_app()
        translator = Translator("en")
        self.assertEqual(translator.tr("no.such.key"), "no.such.key")
        self.assertEqual(translator.tr("desktop.sideMenu.archived"), "Archived ({count})")

    def test_error_display_for_error_text(self):
        translator = Translator("en")
        shown = translator.errorDisplay({"code": "setting_empty", "message": "x",
                                         "params": {"field": "sensitive terms"}})
        self.assertEqual(shown, {"key": "errors.setting_empty", "params": {
            "field": {"key": "labels.sensitive_terms", "params": {}}}})
        already = {"key": "send.notSent", "params": {}}
        self.assertEqual(translator.errorDisplay(already), already)
        self.assertEqual(translator.errorDisplay({"code": "provider_error", "message": "raw",
                                                  "status": 429})["verbatim"], "raw")

    def test_languages_lists_english_first(self):
        gui_app()
        languages = Translator("en").languages
        self.assertEqual(languages[0], "en")
        self.assertIn("es", languages)
        self.assertEqual(languages, available_languages())

    def test_desktop_keys_exist_in_every_language_with_same_placeholders(self):
        english = load_language("en").messages
        desktop_keys = [key for key in english if key.startswith("desktop.")]
        self.assertTrue(desktop_keys)
        for code in available_languages():
            messages = load_language(code).messages
            for key in desktop_keys:
                self.assertIn(key, messages, (code, key))
                self.assertEqual(
                    set(PLACEHOLDER_RE.findall(english[key])),
                    set(PLACEHOLDER_RE.findall(messages[key])), (code, key))

    def test_translator_notifies_when_the_language_changes(self):
        gui_app()
        translator = Translator("en")
        changes = []
        translator.languageChanged.connect(lambda: changes.append(translator.language))
        translator.setLanguage("es")
        translator.setLanguage("es")  # same language: no second signal
        translator.setLanguage("xx")  # unknown: falls back to English
        self.assertEqual(changes, ["es", "en"])
        self.assertEqual(translator.tr("chat.new"), "New chat")


class TestAppState(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        gui_app()

    def test_slots_change_the_properties(self):
        from codeveil.desktop.appstate import AppState

        state = AppState(Translator("en"))
        state.setOpenChatId("c1")
        state.togglePanel()
        state.toggleSideMenu()
        state.setTheme("dark")
        state.setTheme("bogus")
        state.setLanguage("es")
        self.assertEqual(state.openChatId, "c1")
        self.assertTrue(state.panelOpen)
        self.assertFalse(state.sideMenuOpen)
        self.assertEqual(state.theme, "dark")
        self.assertTrue(state.dark)
        self.assertEqual(state.language, "es")
        state.setTheme("light")
        self.assertFalse(state.dark)

    def test_context_tab(self):
        from codeveil.desktop.appstate import AppState
        state = AppState(Translator("en"))
        self.assertEqual(state.contextTab, "files")
        self.assertFalse(state.panelOpen)
        state.setContextTab("bogus")
        self.assertEqual(state.contextTab, "files")
        state.showContext("review")
        self.assertEqual(state.contextTab, "review")
        self.assertTrue(state.panelOpen)
        state.setContextTab("names")
        self.assertEqual(state.contextTab, "names")
        state.setContextTab("files")
        self.assertEqual(state.contextTab, "files")
        state.openSettings(2)
        self.assertTrue(state.settingsOpen)
        self.assertEqual(state.settingsTab, 2)
        state.closeSettings()
        self.assertFalse(state.settingsOpen)


class TestMainQml(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        gui_app()

    def _load(self, language):
        from codeveil.desktop.app import DesktopShell

        messages = []
        from PySide6.QtCore import qInstallMessageHandler

        previous = qInstallMessageHandler(lambda mode, context, text: messages.append(text))
        try:
            shell = DesktopShell(language)
            loaded = shell.load()
            spin_until(lambda: False, 300)  # let bindings and animations settle
            window = shell.window
            state_checks = (
                window is not None and window.property("title") == "codeveil"
            )
            shell.app_state.openSettings(-1)
            shell.app_state.togglePanel()
            shell.app_state.setTheme("dark")
            spin_until(lambda: False, 300)
            shell.close()
        finally:
            qInstallMessageHandler(previous)
        # The offscreen platform has no font directory: unrelated to the QML.
        messages = [m for m in messages if not m.startswith("QFontDatabase")]
        return loaded, state_checks, shell.warnings, messages

    def test_main_qml_loads_without_warnings_in_english_and_spanish(self):
        for language in ("en", "es"):
            loaded, title_ok, warnings, messages = self._load(language)
            self.assertTrue(loaded, (language, warnings, messages))
            self.assertTrue(title_ok)
            self.assertEqual(warnings, [], language)
            self.assertEqual(messages, [], language)


if __name__ == "__main__":
    unittest.main()
