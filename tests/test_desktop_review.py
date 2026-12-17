"""Right panel (preview and last send review) tests. Skips without PySide6."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    import PySide6  # noqa: F401
except ImportError:  # pragma: no cover - depends on the environment
    raise unittest.SkipTest("PySide6 is not installed")

from PySide6.QtCore import qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from service_base import GOLDEN_FRAGMENTS, GOLDEN_PROMPT, ServiceHome  # noqa: E402
from test_desktop_shell import gui_app, spin_until  # noqa: E402

from codeveil.desktop.bridge.review import ReviewBridge, server_text, shape_review  # noqa: E402

REPORT = {
    "kept": {"types": ["String", "Int"], "other": []},
    "strings_total": 4,
    "strings_interpolated": 1,
    "new_in_prompt": ["NEW_a"],
    "plain_words_matching": [],
    "declared_but_kept": ["Foo"],
    "errors": ["leak: sensitive term in the output"],
    "warnings": ["warning: sequence of 8 or more digits", "custom"],
    "counts": {"var": 2, "class": 3},
}


class TestShaping(unittest.TestCase):

    def test_server_text_maps_known_texts(self):
        self.assertEqual(server_text("leak: original name in the output (alias: C1)"),
                         {"text": "leak: original name in the output (alias: C1)",
                          "key": "server.leakNameAlias", "params": {"alias": "C1"}})
        item = server_text("round-trip error: first differing token at position 7 (type name)")
        self.assertEqual((item["key"], item["params"]),
                         ("server.roundtrip", {"position": 7, "type": "name"}))
        self.assertEqual(server_text("something else")["key"], "")

    def test_review_shape(self):
        self.assertIsNone(shape_review(None))
        shaped = shape_review(REPORT)
        self.assertEqual(shaped["aliasList"], "3 class, 2 var")
        self.assertEqual(shaped["stringsTotal"], 4)
        self.assertEqual([item["key"] for item in shaped["errors"]], ["server.leakTerm"])
        titles = [section["titleKey"] for section in shaped["lists"]]
        self.assertEqual(titles, ["review.newInPrompt", "review.declaredKept", "review.warnings"])
        warnings = shaped["lists"][-1]
        self.assertEqual(warnings["count"], 2)
        self.assertEqual(warnings["items"][0]["key"], "server.warnDigits")
        self.assertEqual(warnings["items"][1]["key"], "")
        self.assertEqual(shaped["kept"], [{"category": "other", "text": ""},
                                          {"category": "types", "text": "String, Int"}])


class PanelCase(ServiceHome):

    @classmethod
    def setUpClass(cls):
        gui_app()

    def setUp(self):
        super().setUp()
        # Registered after the home cleanup, so it runs first: no worker
        # still reads a chat file while the temporary home is removed.
        self.addCleanup(lambda: self.tasks.wait_for_done(5000))
        from codeveil.desktop.appstate import AppState
        from codeveil.desktop.bridge.context import AppEvents, BridgeContext
        from codeveil.desktop.bridge.tasks import TaskRunner
        from codeveil.desktop.i18n import Translator

        self.state = AppState(Translator("en"))
        self.events = AppEvents()
        self.tasks = TaskRunner()
        ctx = BridgeContext(self.service, self.tasks, self.state, self.events)
        self.bridge = ReviewBridge(ctx)


class TestBridge(PanelCase):

    def test_preview_flow(self):
        chat = self.create_chat(terms=["Secret"])
        self.state.setOpenChatId(chat["id"])
        result = self.call(self.service.preview, chat["id"],
                           {"message": GOLDEN_PROMPT, "fragments": GOLDEN_FRAGMENTS})
        self.events.previewReady.emit(result)
        self.assertTrue(self.bridge.previewVisible)
        self.assertTrue(self.state.panelOpen)
        self.assertEqual(self.state.contextTab, "review")
        # The message, then one closed box per file (real name, then alias).
        self.assertEqual([seg["key"] for seg in self.bridge.preview["segments"]],
                         ["header", "new", "file:Cls1.kt", "file:Cls2.kt"])
        files = self.bridge.preview["segments"][2:]
        self.assertEqual([seg["name"] for seg in files],
                         ["BookRepository.kt \u2192 Cls1.kt", "BookApi.kt \u2192 Cls2.kt"])
        self.assertEqual([(seg["real"], seg["alias"]) for seg in files],
                         [("BookRepository.kt", "Cls1.kt"), ("BookApi.kt", "Cls2.kt")])
        self.assertEqual([seg["sideKey"] for seg in files], ["", ""])
        # File boxes carry their language, for syntax colors in the panel.
        self.assertEqual([seg["language"] for seg in files], ["kotlin", "kotlin"])
        self.assertEqual([seg["open"] for seg in files], [False, False])
        self.assertNotIn("File: Cls1.kt", self.bridge.preview["segments"][1]["text"])
        self.assertTrue(self.bridge.lastReview)  # the preview report is the review in memory
        self.assertEqual(self.bridge.canSend, not self.bridge.preview["hasErrors"])
        self.bridge.hidePreview()
        self.assertFalse(self.bridge.previewVisible)
        self.assertFalse(self.bridge.canSend)

    def test_changing_the_box_drops_the_leaks_of_its_preview(self):
        self.state.setOpenChatId("")
        self.bridge.showPreview({"report": REPORT, "blocking": False, "markdown": "x",
                                 "messages": [], "chat_id": ""})
        self.assertTrue(self.bridge.lastReview["errors"])
        self.bridge.contentChanged()
        self.assertFalse(self.bridge.previewVisible)
        self.assertIsNone(self.bridge.lastReview)

    def test_new_chat_forgets_the_review_of_the_draft(self):
        self.state.setOpenChatId("")
        self.bridge.showPreview({"report": REPORT, "blocking": False, "markdown": "x",
                                 "messages": [], "chat_id": ""})
        self.events.chatOpened.emit("")
        self.assertFalse(self.bridge.previewVisible)
        self.assertIsNone(self.bridge.lastReview)

    def test_risk_gates_the_send(self):
        self.bridge.showPreview({"report": REPORT, "blocking": False, "markdown": "x", "messages": []})
        self.assertTrue(self.bridge.preview["hasErrors"])
        self.assertFalse(self.bridge.canSend)
        self.bridge.setRiskAccepted(True)
        self.assertTrue(self.bridge.canSend)
        self.bridge.showPreview({"report": REPORT, "blocking": True, "markdown": "x", "messages": []})
        self.bridge.setRiskAccepted(True)
        self.assertFalse(self.bridge.canSend)

    def test_last_review_loads_from_the_chat(self):
        chat = self.create_chat()
        self.state.setOpenChatId(chat["id"])
        self.events.chatOpened.emit(chat["id"])
        spin_until(lambda: False, 100)
        self.assertIsNone(self.bridge.lastReview)
        # A send that did not go out keeps its report in memory.
        self.events.sendFinished.emit(chat["id"], {"ok": False, "report": REPORT})
        self.assertEqual(self.bridge.lastReview["stringsTotal"], 4)

    def test_last_sent_message_follows_the_open_chat(self):
        chat = self.create_chat()
        sent = {chat["id"]: {"turn": 1, "text": "class Cls1", "prompt": "=== system ===\nh",
                             "system": "h",
                             "messages": [{"role": "user", "content": "class Cls1"}]}}
        self.service.last_sent = lambda chat_id, language=None: sent.get(chat_id)
        self.state.setOpenChatId(chat["id"])
        self.events.chatOpened.emit(chat["id"])
        self.assertTrue(spin_until(lambda: self.bridge.lastSent == "class Cls1", 3000))
        self.assertEqual(self.bridge.lastPrompt, "=== system ===\nh")
        self.assertEqual([s["key"] for s in self.bridge.lastSegments], ["header", "new"])
        self.bridge.copyLastPrompt()
        self.assertEqual(QGuiApplication.clipboard().text(), "=== system ===\nh")
        self.events.chatOpened.emit("")
        self.assertEqual(self.bridge.lastSent, "")
        self.assertEqual(self.bridge.lastPrompt, "")
        self.assertEqual(self.bridge.lastSegments, [])

    def test_a_started_send_shows_what_it_carries_at_once(self):
        chat = self.create_chat()
        self.state.setOpenChatId(chat["id"])
        preview = {"system": "h", "markdown": "=== system ===\nh\n\n=== user ===\nfn1",
                   "messages": [{"role": "user", "content": "old"},
                                {"role": "assistant", "content": "ok"},
                                {"role": "user", "content": "fn1"}]}
        self.events.sendPreviewed.emit("other", preview)
        self.assertEqual(self.bridge.lastSent, "")
        self.events.sendPreviewed.emit(chat["id"], preview)
        self.assertEqual(self.bridge.lastSent, "fn1")
        self.assertEqual(self.bridge.lastPrompt, preview["markdown"])
        # The same boxes as the preview, the last one titled as sent.
        segments = self.bridge.lastSegments
        self.assertEqual([s["key"] for s in segments], ["header", "previous", "new"])
        self.assertEqual(segments[-1]["titleKey"], "review.segmentSent")
        self.assertEqual(segments[-1]["text"], "fn1")
        self.assertEqual(segments[0]["text"], "h")

    def test_preview_of_a_chat_no_longer_open_is_not_shown(self):
        chat = self.create_chat()
        other = self.create_chat()
        self.state.setOpenChatId(other["id"])
        self.events.previewReady.emit({"report": REPORT, "blocking": False, "markdown": "x",
                                       "messages": [], "chat_id": chat["id"]})
        self.assertFalse(self.bridge.previewVisible)
        self.assertIsNone(self.bridge.lastReview)
        # Remembered for its own chat.
        self.state.setOpenChatId(chat["id"])
        self.events.chatOpened.emit(chat["id"])
        self.assertEqual(self.bridge.lastReview["stringsTotal"], 4)

    def test_settings_or_open_chat_changes_hide_the_preview(self):
        chat = self.create_chat()
        self.state.setOpenChatId(chat["id"])
        for emit in (self.events.settingsChanged.emit,
                     lambda: self.events.chatChanged.emit(chat["id"])):
            self.events.previewReady.emit({"report": REPORT, "markdown": "x", "messages": [],
                                           "chat_id": chat["id"]})
            self.assertTrue(self.bridge.previewVisible)
            emit()
            self.assertFalse(self.bridge.previewVisible)

    def test_copy_and_clamp(self):
        self.bridge.showPreview({"report": REPORT, "markdown": "final text", "messages": []})
        self.bridge.copyText()
        self.assertEqual(QGuiApplication.clipboard().text(), "final text")
        self.assertEqual(self.bridge.clampPanelWidth(100, 1000), 300)
        self.assertEqual(self.bridge.clampPanelWidth(950, 1000), 900)
        self.assertEqual(self.bridge.clampPanelWidth(950, 1000, 56), 844)
        self.assertEqual(self.bridge.panelWidthMax(1000, 264), 636)


class TestQml(PanelCase):

    def test_right_panel_loads_without_warnings(self):
        from codeveil.desktop.app import DesktopShell

        messages = []
        previous = qInstallMessageHandler(lambda mode, context, text: messages.append(text))
        try:
            shell = DesktopShell("en")
            self.assertTrue(shell.load())
            review = shell.bridges["review"]
            shell.app_state.setPanelOpen(True)
            review.showPreview({"report": REPORT, "blocking": False,
                                "markdown": "final text", "messages": [],
                                "error": {"code": "leaks_detected", "message": "Leaks", "params": {}}})
            spin_until(lambda: False, 400)
            review.hidePreview()
            spin_until(lambda: False, 100)
            shell.close()
        finally:
            qInstallMessageHandler(previous)
        messages = [m for m in messages if not m.startswith("QFontDatabase")]
        self.assertEqual(shell.warnings, [])
        self.assertEqual(messages, [])


if __name__ == "__main__":
    unittest.main()


class TestSideKeys(unittest.TestCase):
    """A pull request file box says Before/After, or New/Removed when the
    file has a single side."""

    def test_side_keys(self):
        from codeveil.desktop.bridge.review import _set_side_keys

        def box(real, side, folder="app"):
            return {"real": real, "side": side, "folder": folder, "sideKey": ""}
        items = [box("A.kt", "base"), box("A.kt", "head"), box("New.kt", "head"),
                 box("Old.kt", "base"), box("A.kt", "head", "other"), box("x", "")]
        _set_side_keys(items)
        self.assertEqual([item["sideKey"] for item in items], [
            "context.sideBase", "context.sideHead", "context.sideAdded",
            "context.sideRemoved", "context.sideAdded", ""])


class TestHighlighterMarks(unittest.TestCase):
    """The review's code boxes paint leaks over the syntax colors."""

    def test_leak_marks_keep_syntax_and_add_background(self):
        from PySide6.QtGui import QGuiApplication, QTextDocument
        from codeveil.desktop.highlighter import CodeHighlighter
        _app = QGuiApplication.instance() or QGuiApplication([])
        document = QTextDocument("class A {\n    val x = BookVault\n}\n")
        start = document.toPlainText().index("BookVault")
        highlighter = CodeHighlighter(document, "kotlin", {"keyword": "#112233", "leak": "#ff0000"},
                                      [[start, len("BookVault")]])
        def colors(block):
            return [(r.start, r.format.background().color().name(),
                     r.format.foreground().color().name()) for r in block.layout().formats()]
        line = document.findBlockByNumber(1)
        self.assertIn((start - line.position(), "#ff0000"),
                      [(s, bg) for s, bg, _fg in colors(line)])
        self.assertEqual(colors(document.findBlockByNumber(0))[0][2], "#112233")
        self.assertTrue(highlighter)

    def test_live_highlighter_follows_the_typing(self):
        from PySide6.QtGui import QGuiApplication, QTextCursor, QTextDocument
        from PySide6.QtTest import QTest
        from codeveil.desktop.highlighter import CodeHighlighter
        _app = QGuiApplication.instance() or QGuiApplication([])
        document = QTextDocument("val a = 1\nval b = 2\n")
        document.documentLayout()  # edits are only signalled with a layout, as in a TextArea
        colors = {"keyword": "#112233", "comment": "#445566"}
        highlighter = CodeHighlighter(document, "kotlin", colors, live=True)
        def foregrounds(number):
            return {r.format.foreground().color().name()
                    for r in document.findBlockByNumber(number).layout().formats()}
        cursor = QTextCursor(document)
        cursor.insertText("/* ")  # opens a comment over every line below
        # The edited line is painted at once with the new ranges...
        self.assertEqual(foregrounds(0), {"#445566"})
        # ...and the lines below a moment later.
        QTest.qWait(CodeHighlighter.LIVE_DELAY_MS + 150)
        self.assertEqual(foregrounds(1), {"#445566"})
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, 3)
        cursor.removeSelectedText()
        QTest.qWait(CodeHighlighter.LIVE_DELAY_MS + 150)
        self.assertEqual(foregrounds(1), {"#112233"})
        self.assertTrue(highlighter)


class TestSentFiles(unittest.TestCase):
    """The files under a sent message: one per file, pull request sides
    tagged like the Files tab."""

    def test_sides_of_one_file_share_an_entry(self):
        from codeveil.desktop.bridge.timeline import sent_files
        files = sent_files(["base/app/src/A.kt", "head/app/src/A.kt", "head/app/B.kt",
                            "base/app/C.kt", "notes.txt"])
        self.assertEqual(files, [
            {"name": "app/src/A.kt", "status": "M"},
            {"name": "app/B.kt", "status": "A"},
            {"name": "app/C.kt", "status": "D"},
            {"name": "notes.txt", "status": ""}])
