"""Timeline bridge, model and QML. The whole module skips without PySide6."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    import PySide6  # noqa: F401
except ImportError:  # pragma: no cover - depends on the environment
    raise unittest.SkipTest("PySide6 is not installed")

from service_base import GOLDEN_INPUT_DOC, FakeProviderService  # noqa: E402
from test_desktop_shell import gui_app, spin_until  # noqa: E402

from codeveil.desktop.appstate import AppState  # noqa: E402
from codeveil.desktop.bridge import timeline as timeline_module  # noqa: E402
from codeveil.desktop.bridge.context import AppEvents, BridgeContext  # noqa: E402
from codeveil.desktop.bridge.tasks import TaskRunner  # noqa: E402
from codeveil.desktop.bridge.timeline import (  # noqa: E402
    TimelineBridge,
    build_entries,
    error_view,
    response_parts,
    send_summary_view,
    server_text,
    timing_view,
)
from codeveil.desktop.i18n import Translator  # noqa: E402
from codeveil.desktop.models.timeline import TimelineModel  # noqa: E402


class TestPureHelpers(unittest.TestCase):

    def test_timing_view(self):
        self.assertEqual(timing_view({"total_ms": 47400, "first_ms": 9100}),
                         {"key": "timeline.timingFirst", "params": {"total": "47", "first": "9"}})
        self.assertEqual(timing_view({"total_ms": 120, "first_ms": None}),
                         {"key": "timeline.timing", "params": {"total": "1"}})
        for bad in (None, {}, {"total_ms": "5"}, "x"):
            self.assertEqual(timing_view(bad), {})

    def test_server_text_maps_known_texts_and_keeps_the_rest(self):
        self.assertEqual(server_text("2 new, 1 updated, 0 unchanged"),
                         {"key": "server.sendSummary",
                          "params": {"new": 2, "updated": 1, "unchanged": 0}})
        self.assertEqual(server_text("unknown alias Cls9"), {"text": "unknown alias Cls9"})

    def test_send_summary_is_hidden_when_every_count_is_zero(self):
        self.assertEqual(send_summary_view("0 new, 0 updated, 0 unchanged"), {})
        self.assertEqual(send_summary_view(""), {})
        self.assertEqual(send_summary_view("0 new, 1 updated, 0 unchanged")["key"],
                         "server.sendSummary")
        self.assertEqual(send_summary_view("unknown alias Cls9"), {"text": "unknown alias Cls9"})

    def test_provider_error_message_stays_verbatim(self):
        view = error_view({"code": "provider_error", "message": "quota <b>exceeded</b>",
                           "status": 429})
        self.assertEqual(view["key"], "error.provider")
        self.assertEqual(view["params"], {"status": 429})
        self.assertEqual(view["verbatim"], "quota <b>exceeded</b>")
        self.assertTrue(view["retryable"])
        other = error_view({"code": "chat_archived", "message": "archived", "params": {}})
        self.assertEqual(other, {"key": "errors.chat_archived", "params": {},
                                 "retryable": True})
        unknown = error_view({"code": "nope", "message": "service text"}, retryable=False)
        self.assertEqual((unknown["key"], unknown["verbatim"], unknown["retryable"]),
                         ("", "service text", False))
        self.assertEqual(error_view(None)["key"], "error.unknown")

    def test_auto_title_is_followed_for_about_90_seconds(self):
        self.assertEqual(timeline_module.TITLE_ATTEMPTS, 60)
        self.assertGreaterEqual(
            timeline_module.TITLE_ATTEMPTS * timeline_module.TITLE_INTERVAL_MS, 90000)

    def test_response_parts_split_code_and_never_pass_raw_html(self):
        turn = {"segments": [
            {"type": "text", "text": "# Title\n\n<img src=http://x/a.png> [x](javascript:alert(1))"},
            {"type": "code", "lang": "kotlin", "name": "A.kt", "code": "val a = \"<b>\"",
             "language": "kotlin", "variant": "", "source": "tag", "variant_auto": False},
            {"type": "text", "text": "see [docs](https://example.com)"},
        ]}
        parts = response_parts(turn)
        self.assertEqual([part["type"] for part in parts], ["rich", "code", "rich"])
        self.assertNotIn("<img", parts[0]["html"])
        self.assertIn("&lt;img", parts[0]["html"])
        self.assertNotIn("javascript:", parts[0]["html"].replace("[x](javascript:", ""))
        self.assertNotIn('href="javascript', parts[0]["html"])
        self.assertEqual(parts[1], {"type": "code", "lang": "kotlin", "name": "A.kt",
                                    "code": "val a = \"<b>\"", "index": 1,
                                    "language": "kotlin", "variant": "", "source": "tag",
                                    "auto": False, "unknown": False})
        self.assertIn('<a href="https://example.com">docs</a>', parts[2]["html"])

    def test_code_parts_carry_the_block_language_of_the_segment(self):
        turn = {"segments": [
            {"type": "code", "lang": "", "name": "", "code": "<a/>", "language": "xml",
             "variant": "android", "source": "lexer", "variant_auto": True},
            {"type": "text", "text": "and"},
            {"type": "code", "lang": "", "name": "", "code": "x y", "language": "",
             "variant": "", "source": "none", "variant_auto": False},
            {"type": "code", "lang": "", "name": "", "code": "z", "language": "",
             "variant": "", "source": "user", "variant_auto": False},
            {"type": "code", "lang": "", "name": "", "code": "w", "language": "kotlin",
             "variant": "android", "source": "user", "variant_auto": False},
        ]}
        parts = [p for p in response_parts(turn) if p["type"] == "code"]
        self.assertEqual([p["index"] for p in parts], [0, 2, 3, 4])
        self.assertEqual((parts[0]["language"], parts[0]["variant"], parts[0]["auto"]),
                         ("xml", "android", True))
        self.assertTrue(parts[1]["unknown"])
        self.assertFalse(parts[1]["auto"])
        # Plain text chosen by the user: no warning, no tag.
        self.assertEqual((parts[2]["language"], parts[2]["unknown"], parts[2]["auto"]),
                         ("", False, False))
        # A variant the language does not declare is dropped.
        self.assertEqual(parts[3]["variant"], "")

    def test_build_entries_numbers_responses_and_attaches_fragments(self):
        chat = {"turns": [
            {"n": 1, "role": "message", "text": "hi", "summary": "1 new, 0 updated, 0 unchanged"},
            {"n": 2, "role": "response", "text": "a", "summary": "", "segments": [
                {"type": "text", "text": "a"}], "warnings": ["x"], "model": "m1",
             "reasoning": "because"},
            {"n": 3, "role": "message", "text": "again", "summary": ""},
            {"n": 4, "role": "response", "text": "b", "summary": "", "segments": []},
        ]}
        rows = build_entries(chat, {1: ["A.kt"]})
        self.assertEqual([row["kind"] for row in rows],
                         ["message", "response", "message", "response"])
        self.assertEqual(rows[0]["fragments"], ["A.kt"])
        self.assertEqual(rows[0]["summary"]["key"], "server.sendSummary")
        self.assertEqual((rows[1]["number"], rows[3]["number"]), (1, 2))
        self.assertEqual(rows[1]["modelName"], "m1")
        self.assertEqual(rows[1]["reasoning"], "because")
        self.assertEqual(rows[1]["notices"], [{"text": "x"}])
        self.assertNotIn("tokens", rows[1])


class TestTimelineModel(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        gui_app()

    def test_set_entries_keeps_the_unchanged_prefix(self):
        model = TimelineModel()
        model.set_entries([{"key": "t1", "kind": "message"}, {"key": "pending", "kind": "pending"}])
        removed, inserted = [], []
        model.rowsRemoved.connect(lambda _p, first, last: removed.append((first, last)))
        model.rowsInserted.connect(lambda _p, first, last: inserted.append((first, last)))
        model.set_entries([{"key": "t1", "kind": "message"}, {"key": "t2", "kind": "message"},
                           {"key": "t3", "kind": "response"}])
        self.assertEqual(removed, [(1, 1)])
        self.assertEqual(inserted, [(1, 2)])
        self.assertEqual(model.count, 3)
        self.assertTrue(model.update("t3", text="x"))
        self.assertEqual(model.rows[2]["text"], "x")


class BridgeCase(FakeProviderService):

    def setUp(self):
        super().setUp()
        gui_app()
        self.events = AppEvents()
        self.tasks = TaskRunner()
        self.app_state = AppState(Translator("en"))
        self.ctx = BridgeContext(self.service, self.tasks, self.app_state, self.events)
        self.bridge = TimelineBridge(self.ctx)
        self.addCleanup(lambda: self.tasks.wait_for_done(5000))

    def sent_chat(self):
        result = self.call(self.service.draft_send, dict(GOLDEN_INPUT_DOC))
        self.assertTrue(result["ok"], result)
        return result["chat_id"]

    def open(self, chat_id):
        self.events.chatOpened.emit(chat_id)
        self.assertTrue(spin_until(lambda: not self.bridge.loading and self.bridge.model.count))

    def kinds(self):
        return [row["kind"] for row in self.bridge.model.rows]


class TestTimelineBridge(BridgeCase):

    def test_draft_shows_the_draft_empty_text(self):
        self.events.chatOpened.emit("")
        self.assertTrue(self.bridge.draft)
        self.assertEqual(self.bridge.emptyKey, "timeline.draftEmpty")
        self.assertEqual(self.bridge.model.count, 0)
        self.assertEqual(self.bridge.titleKey, "chat.new")

    def test_open_chat_loads_turns_with_fragment_chips(self):
        chat_id = self.sent_chat()
        self.open(chat_id)
        self.assertEqual(self.kinds(), ["message", "response"])
        message, response = self.bridge.model.rows
        self.assertEqual(sorted(message["fragments"]), ["BookApi.kt", "BookRepository.kt"])
        self.assertEqual(response["number"], 1)
        self.assertEqual(response["modelName"], "model-one")
        types = [part["type"] for part in response["parts"]]
        self.assertIn("code", types)
        # The restored markdown rides along for the right-click copy.
        self.assertIn("```", response["text"])
        self.assertIn("rich", types)
        # Restored: the real names are back, no alias in the code block.
        code = [part for part in response["parts"] if part["type"] == "code"][0]["code"]
        self.assertNotIn("Cls1", code)

    def test_live_send_shows_pending_and_live_rows_then_the_real_turns(self):
        chat_id = self.sent_chat()
        self.open(chat_id)
        # The saved response notes how long it took (a full call: total only).
        self.assertEqual(self.bridge.model.rows[1]["timing"]["key"], "timeline.timing")
        self.events.sendStarted.emit(chat_id)
        self.events.sendStartedWithText.emit(chat_id, "next question", ["A.kt"])
        self.assertEqual(self.kinds(), ["message", "response", "pending"])
        self.assertEqual(self.bridge.model.rows[2]["text"], "next question")
        self.assertEqual(self.bridge.model.rows[2]["stage"], "waiting")
        self.assertGreater(self.bridge.model.rows[2]["startedMs"], 0)
        self.events.liveEvent.emit(chat_id, "stage", {"stage": "thinking"})
        self.assertEqual(self.bridge.model.rows[2]["stage"], "thinking")
        self.assertEqual(self.bridge.model.rows[2]["status"], "answering")
        self.assertEqual(self.kinds(), ["message", "response", "pending"])
        self.events.liveEvent.emit(chat_id, "stage", {"stage": "bogus"})
        self.assertEqual(self.bridge.model.rows[2]["stage"], "thinking")
        self.events.liveEvent.emit(chat_id, "reasoning", {"append": "think"})
        self.events.liveEvent.emit(chat_id, "reasoning", {"append": "ing"})
        self.events.liveEvent.emit(chat_id, "text", {"full": "Answer"})
        self.events.liveEvent.emit("other", "text", {"full": "ignored"})
        rows = self.bridge.model.rows
        self.assertEqual(self.kinds(), ["message", "response", "pending", "live"])
        self.assertEqual(rows[2]["status"], "answering")
        self.events.liveEvent.emit(chat_id, "stage", {"stage": "writing"})
        self.assertEqual(self.bridge.model.rows[2]["stage"], "writing")
        self.assertEqual((rows[3]["reasoning"], rows[3]["text"]), ("thinking", "Answer"))
        # A reload during the send keeps the provisional rows.
        self.events.chatChanged.emit(chat_id)
        self.assertTrue(spin_until(lambda: not self.bridge.loading))
        self.assertEqual(self.kinds(), ["message", "response", "pending", "live"])
        self.call(self.service.send, chat_id, dict(GOLDEN_INPUT_DOC, message="next question"))
        self.events.sendFinished.emit(chat_id, {"ok": True, "chat_id": chat_id})
        self.assertTrue(spin_until(lambda: self.bridge.model.count == 4
                                   and "pending" not in self.kinds()))
        self.assertEqual(self.kinds(), ["message", "response", "message", "response"])

    def test_failed_send_marks_the_pending_bubble(self):
        self.events.sendStartedWithText.emit("", "hello", [])
        self.events.liveEvent.emit("", "text", {"append": "par"})
        self.events.sendFinished.emit("", {"ok": False, "error": {
            "code": "provider_error", "message": "rate limited", "status": 429}})
        self.assertEqual(self.kinds(), ["pending"])
        row = self.bridge.model.rows[0]
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["error"]["verbatim"], "rate limited")

    def test_dismissing_a_failed_send_removes_its_bubble(self):
        self.events.sendStartedWithText.emit("", "hello", [])
        self.events.sendFinished.emit("", {"ok": False, "error": {"code": "x", "message": "m"}})
        self.assertEqual(self.bridge.model.rows[0]["status"], "failed")
        self.events.failedSendDismissed.emit("other")
        self.assertEqual(self.kinds(), ["pending"])
        self.events.failedSendDismissed.emit("")
        self.assertEqual(self.kinds(), [])

    def test_a_running_send_is_not_removed_by_a_dismissal(self):
        self.events.sendStartedWithText.emit("", "hello", [])
        self.events.failedSendDismissed.emit("")
        self.assertEqual(self.kinds(), ["pending"])

    def test_retry_turns_the_failed_bubble_into_a_sending_one(self):
        self.events.sendStartedWithText.emit("", "hello", ["A.kt"])
        self.events.sendFinished.emit("", {"ok": False, "error": {"code": "x", "message": "m"}})
        self.events.sendStarted.emit("")
        self.events.sendStartedWithText.emit("", "hello", ["A.kt"])
        self.assertEqual(self.kinds(), ["pending"])
        row = self.bridge.model.rows[0]
        self.assertEqual((row["status"], row["error"]), ("sending", {}))

    def test_draft_send_switches_to_the_saved_chat(self):
        self.events.sendStartedWithText.emit("", "hello", [])
        chat_id = self.sent_chat()
        self.events.sendFinished.emit("", {"ok": True, "chat_id": chat_id})
        self.assertEqual(self.bridge.chatId, chat_id)
        self.assertTrue(spin_until(lambda: self.kinds() == ["message", "response"]))

    def test_archived_chat_is_read_only_until_unarchived(self):
        chat_id = self.sent_chat()
        self.call(self.service.archive, chat_id)
        self.open(chat_id)
        self.assertTrue(self.bridge.archived)
        changed = []
        self.events.chatsChanged.connect(lambda: changed.append(True))
        self.bridge.unarchive()
        self.assertTrue(spin_until(lambda: not self.bridge.archived and changed))

    def test_failed_unarchive_shows_its_error_and_keeps_the_turns(self):
        from codeveil.errors import AppError, ErrorCode

        chat_id = self.sent_chat()
        self.call(self.service.archive, chat_id)
        self.open(chat_id)
        self.assertEqual(self.bridge.unarchiveError, {})

        def refuse(_chat_id):
            raise AppError(ErrorCode.CHAT_NOT_FOUND, "the chat does not exist")

        self.service.unarchive = refuse
        self.bridge.unarchive()
        self.assertTrue(spin_until(lambda: self.bridge.unarchiveError != {}))
        self.assertEqual(self.bridge.unarchiveError["key"], "errors.chat_not_found")
        self.assertEqual(self.bridge.loadError, {})
        self.assertTrue(self.bridge.archived)
        self.assertEqual(self.kinds(), ["message", "response"])
        # Opening another chat clears it.
        self.events.chatOpened.emit("")
        self.assertEqual(self.bridge.unarchiveError, {})

    def test_send_rejected_for_leaks_is_not_retryable(self):
        self.events.sendStartedWithText.emit("", "hello", [])
        self.events.sendFinished.emit("", {"ok": False, "retryable": False, "error": {
            "code": "leaks_detected", "message": "leaks detected"}})
        error = self.bridge.model.rows[0]["error"]
        self.assertFalse(error["retryable"])
        self.assertEqual(error["key"], "errors.leaks_detected")
        self.events.sendStartedWithText.emit("", "hello", [])
        self.events.sendFinished.emit("", {"ok": False, "error": {"code": "x", "message": "m"}})
        self.assertTrue(self.bridge.model.rows[0]["error"]["retryable"])

    def test_new_chat_during_a_draft_send_shows_an_empty_draft(self):
        old = {"fragments": [], "send_key": "draft:1"}
        self.events.sendStarted.emit("")
        self.events.sendStartedWithText.emit("", "hello", old)
        self.events.liveEvent.emit("", "text", {"append": "par", "send_key": "draft:1"})
        self.assertEqual(self.kinds(), ["pending", "live"])
        # "New chat": the draft is reset even though it was already a draft.
        self.events.chatOpened.emit("")
        self.assertEqual(self.kinds(), [])
        # The old draft's send goes on: none of it reaches the new draft.
        self.events.liveEvent.emit("", "text", {"append": "tial", "send_key": "draft:1"})
        self.assertEqual(self.kinds(), [])
        chat_id = self.sent_chat()
        self.events.sendFinished.emit("", {"ok": True, "chat_id": chat_id, "send_key": "draft:1"})
        self.assertEqual(self.bridge.chatId, "")
        self.assertTrue(self.bridge.draft)
        # The new draft's own send is shown and followed.
        self.events.sendStartedWithText.emit("", "second", {"fragments": [], "send_key": "draft:2"})
        self.events.sendFinished.emit("", {"ok": False, "send_key": "draft:1",
                                           "error": {"code": "x", "message": "m"}})
        self.assertEqual(self.bridge.model.rows[0]["status"], "sending")
        self.events.sendFinished.emit("", {"ok": False, "send_key": "draft:2",
                                           "error": {"code": "x", "message": "m"}})
        self.assertEqual(self.bridge.model.rows[0]["status"], "failed")

    def test_failed_bubble_survives_a_reload(self):
        chat_id = self.sent_chat()
        self.open(chat_id)
        self.events.sendStartedWithText.emit(chat_id, "next", [])
        self.events.sendFinished.emit(chat_id, {"ok": False, "error": {"code": "x", "message": "m"}})
        self.assertEqual(self.kinds(), ["message", "response", "pending"])
        self.events.chatChanged.emit(chat_id)
        self.assertTrue(spin_until(lambda: not self.bridge.loading))
        self.assertEqual(self.kinds(), ["message", "response", "pending"])
        self.assertEqual(self.bridge.model.rows[2]["status"], "failed")
        # Opening another chat drops it.
        self.events.chatOpened.emit("")
        self.assertEqual(self.kinds(), [])

    def test_block_language_options_follow_the_chat(self):
        chat_id = self.sent_chat()
        self.open(chat_id)
        options = self.bridge.blockLanguages
        items = [(item["language"], item["variant"]) for item in options["items"]]
        # The chat's units first (Kotlin only), then the others, then plain text.
        self.assertEqual(items[0], ("kotlin", ""))
        self.assertEqual(items[-1], ("", ""))
        self.assertIn(("xml", "android"), items)
        self.assertEqual(options["dividers"], [1, len(items) - 1])
        self.assertEqual(options["items"][-1]["label"], {"key": "timeline.plainText", "params": {}})
        self.assertEqual(options["items"][0]["label"], {"key": "language.kotlin", "params": {}})

    def test_set_block_language_calls_the_service_and_replaces_the_block(self):
        chat_id = self.sent_chat()
        self.open(chat_id)
        response = self.bridge.model.rows[1]
        code = [part for part in response["parts"] if part["type"] == "code"][0]
        calls = []

        def set_block_language(cid, turn, index, language, variant):
            # Stub of service.set_block_language: checks the call and the immediate update.
            calls.append((cid, turn, index, language, variant))
            return {"ok": True, "segment": {"type": "code", "lang": "", "name": code["name"],
                                "code": "restored again", "language": language,
                                "variant": variant, "source": "user", "variant_auto": False},
                    "warnings": []}

        self.service.set_block_language = set_block_language
        reloads = []
        self.bridge.reload = lambda: reloads.append(True)
        self.bridge.setBlockLanguage(response["turn"], code["index"], "", "")
        self.assertTrue(spin_until(lambda: reloads))
        self.assertEqual(calls, [(chat_id, response["turn"], code["index"], "", "")])
        replaced = [part for part in self.bridge.model.rows[1]["parts"]
                    if part["type"] == "code" and part["index"] == code["index"]][0]
        self.assertEqual((replaced["code"], replaced["language"], replaced["source"]),
                         ("restored again", "", "user"))

    def test_block_language_choice_is_stored_by_the_service(self):
        chat_id = self.sent_chat()
        self.open(chat_id)
        response = self.bridge.model.rows[1]
        code = [part for part in response["parts"] if part["type"] == "code"][0]
        self.assertEqual(code["language"], "kotlin")
        self.bridge.setBlockLanguage(response["turn"], code["index"], "", "")

        def plain():
            rows = self.bridge.model.rows
            parts = [p for p in rows[1]["parts"] if p["type"] == "code"] if len(rows) > 1 else []
            return bool(parts) and parts[0]["language"] == "" and parts[0]["source"] == "user"

        self.assertTrue(spin_until(plain, 5000))
        self.assertTrue(spin_until(lambda: not self.bridge.loading))
        self.assertTrue(plain())

    def test_failed_block_language_change_reloads_the_chat(self):
        chat_id = self.sent_chat()
        self.open(chat_id)

        def refuse(*_args):
            raise ValueError("invalid block language")

        self.service.set_block_language = refuse
        reloads = []
        self.bridge.reload = lambda: reloads.append(True)
        self.bridge.setBlockLanguage(2, 1, "nope", "")
        self.assertTrue(spin_until(lambda: reloads))
        # No selector without a segment index.
        self.bridge.setBlockLanguage(2, -1, "kotlin", "")
        spin_until(lambda: False, 100)
        self.assertEqual(len(reloads), 1)

    def test_expanded_state_is_kept_per_chat_and_turn(self):
        self.bridge.setExpanded("reasoning/2", True)
        self.assertTrue(self.bridge.isExpanded("reasoning/2"))
        self.assertFalse(self.bridge.isExpanded("reasoning/4"))

    def test_safe_href(self):
        self.assertTrue(self.bridge.safeHref("https://example.com/a"))
        self.assertFalse(self.bridge.safeHref("javascript:alert(1)"))
        self.assertFalse(self.bridge.safeHref("file:///etc/passwd"))


class TestAutoTitle(BridgeCase):

    def test_title_is_followed_after_the_first_send(self):
        timeline_module.TITLE_INTERVAL_MS = 20
        self.addCleanup(setattr, timeline_module, "TITLE_INTERVAL_MS", 1500)
        self.service.config["auto_title"] = True
        chat = self.call(self.service.create_chat, {"goal": "g", "terms": []})
        chat_id = chat["id"]
        self.assertTrue(chat["title_auto"])
        self.events.chatOpened.emit(chat_id)
        self.assertTrue(spin_until(lambda: not self.bridge.loading))
        self.assertEqual(self.bridge.titleKey, "chat.new")
        changed = []
        self.events.chatsChanged.connect(lambda: changed.append(True))
        self.events.sendFinished.emit(chat_id, {"ok": True, "chat_id": chat_id})
        self.assertIn(chat_id, self.bridge._polls)
        self.call(self.service.edit_chat, chat_id, {"title": "Book search", "goal": "g"})
        # The title can show before the poll reports it (a chat reload also
        # reads it), so wait for the poll itself to finish too.
        self.assertTrue(spin_until(lambda: self.bridge.titleText == "Book search"
                                   and not self.bridge.titleTyping
                                   and changed and chat_id not in self.bridge._polls))


class TestTimelineQml(BridgeCase):

    def test_timeline_renders_a_chat_without_warnings(self):
        from PySide6.QtCore import qInstallMessageHandler

        from codeveil.desktop.app import DesktopShell

        chat_id = self.sent_chat()
        messages = []
        previous = qInstallMessageHandler(lambda mode, context, text: messages.append(text))
        try:
            for language in ("en", "es"):
                shell = DesktopShell(language, service=self.service)
                self.assertTrue(shell.load(), shell.warnings)
                shell.events.chatOpened.emit(chat_id)
                bridge = shell.bridges["timeline"]
                self.assertTrue(spin_until(lambda: bridge.model.count == 2))
                shell.events.sendStartedWithText.emit(chat_id, "more", ["A.kt"])
                shell.events.liveEvent.emit(chat_id, "stage", {"stage": "thinking"})
                spin_until(lambda: False, 1100)
                shell.events.liveEvent.emit(chat_id, "reasoning", {"append": "r"})
                shell.events.liveEvent.emit(chat_id, "text", {"append": "t"})
                spin_until(lambda: False, 300)
                shell.events.sendFinished.emit(chat_id, {"ok": False, "error": {
                    "code": "chat_archived", "message": "archived"}})
                shell.app_state.setTheme("dark")
                spin_until(lambda: False, 300)
                shell.events.chatOpened.emit("")
                spin_until(lambda: False, 200)
                self.assertEqual(shell.warnings, [], language)
                shell.close()
        finally:
            qInstallMessageHandler(previous)
        messages = [m for m in messages if not m.startswith("QFontDatabase")]
        self.assertEqual(messages, [])

    def test_failed_bubble_buttons_and_unarchive_error(self):
        from codeveil.desktop.app import DesktopShell
        from codeveil.errors import AppError, ErrorCode

        chat_id = self.sent_chat()
        shell = DesktopShell("es", service=self.service)
        self.addCleanup(shell.close)
        self.assertTrue(shell.load(), shell.warnings)
        window = shell.window
        window.show()
        window.requestActivate()
        shell.events.chatOpened.emit(chat_id)
        bridge = shell.bridges["timeline"]
        self.assertTrue(spin_until(lambda: bridge.model.count == 2))

        def item(name, parent=None):
            # Delegates are visual children only: walk childItems().
            parent = parent or window.contentItem()
            for child in parent.childItems():
                if child.objectName() == name:
                    return child
                found = item(name, child)
                if found is not None:
                    return found
            return None

        def focused():
            focus = window.activeFocusItem()
            return focus.objectName() if focus is not None else ""

        # Rejected for leaks: no Retry, the focus goes to Edit.
        shell.events.sendStartedWithText.emit(chat_id, "more", [])
        shell.events.sendFinished.emit(chat_id, {"ok": False, "retryable": False, "error": {
            "code": "leaks_detected", "message": "leaks detected"}})
        self.assertTrue(spin_until(lambda: focused() == "editButton"))
        retry = [child for child in window.activeFocusItem().parentItem().childItems()
                 if child.objectName() == "retryButton"]
        self.assertFalse(retry[0].property("visible"))
        # Any other failure: Retry is shown and focused first.
        shell.events.sendStartedWithText.emit(chat_id, "more", [])
        shell.events.sendFinished.emit(chat_id, {"ok": False, "error": {
            "code": "provider_error", "message": "rate limited", "status": 429}})
        self.assertTrue(spin_until(lambda: focused() == "retryButton"))
        self.assertTrue(window.activeFocusItem().property("visible"))

        # A failed unarchive is shown next to the archived notice (translated).
        self.call(self.service.archive, chat_id)
        shell.events.chatOpened.emit("")
        shell.events.chatOpened.emit(chat_id)
        self.assertTrue(spin_until(lambda: bridge.archived and bridge.model.count == 2))

        def refuse(_chat_id):
            raise AppError(ErrorCode.CHAT_NOT_FOUND, "the chat does not exist")

        self.service.unarchive = refuse
        bridge.unarchive()
        label = item("unarchiveError")
        self.assertIsNotNone(label)
        self.assertTrue(spin_until(lambda: label.property("text") != ""))
        self.assertEqual(label.property("text"), shell.translator.catalog.t("errors.chat_not_found"))
        self.assertTrue(label.property("visible"))
        self.assertEqual(shell.warnings, [])


if __name__ == "__main__":
    unittest.main()
