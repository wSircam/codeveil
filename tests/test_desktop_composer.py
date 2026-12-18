"""Composer bridge (codeveil.desktop.bridge.composer) over a real service.

Attachments, snippets and ranges, the selectors, review, send (plain and
live), restore on failure, startup gating and privacy (only base names
and code travel). The whole module skips without PySide6.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest

import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from raw_network import raw_network_values  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    import PySide6  # noqa: F401
    HAVE_QT = True
except ImportError:  # pragma: no cover - depends on the environment
    HAVE_QT = False

from service_base import FakeProviderService, ServiceHome  # noqa: E402
from test_api import CODE, KEY, MESSAGE, REAL_NAMES, FakeProvider, config_for  # noqa: E402
from keyring_stub import put_key  # noqa: E402

if HAVE_QT:
    from PySide6.QtCore import QUrl  # noqa: E402

    from codeveil.desktop.appstate import AppState  # noqa: E402
    from codeveil.desktop.bridge import composer as composer_module  # noqa: E402
    from codeveil.desktop.bridge.composer import ComposerBridge, error_display  # noqa: E402
    from codeveil.desktop.bridge.context import AppEvents, BridgeContext  # noqa: E402
    from codeveil.desktop.bridge.tasks import TaskRunner  # noqa: E402
    from codeveil.desktop.i18n import Translator  # noqa: E402
    from test_desktop_settings import QmlCase  # noqa: E402
    from test_desktop_shell import gui_app, spin_until  # noqa: E402
    from test_desktop_startup import WINDOW_FIND  # noqa: E402
else:  # pragma: no cover - depends on the environment
    QmlCase = object

LINES = "".join("line %d\n" % n for n in range(1, 11))
BIG = "".join("line %d\n" % n for n in range(1, 2502))  # over warn_lines


def checked_rows(bridge):
    return [row["checked"] for row in bridge.selection.items()]


class Recorder:
    """Every AppEvents signal, in order: (name, args)."""

    NAMES = ("chatsChanged", "chatOpened", "chatChanged", "previewReady", "sendStarted",
             "sendStartedWithText", "sendFinished", "liveEvent", "sendPreviewed")

    def __init__(self, events):
        self.seen = []
        for name in self.NAMES:
            getattr(events, name).connect(lambda *args, name=name: self.seen.append((name, args)))

    def named(self, name):
        return [args for kind, args in self.seen if kind == name]


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestErrorDisplay(unittest.TestCase):

    def test_provider_error_is_verbatim_after_its_label(self):
        shown = error_display({"code": "provider_error", "message": "Raw body {x}", "status": 429})
        self.assertEqual(shown, {"key": "error.provider", "params": {"status": 429},
                                 "verbatim": "Raw body {x}"})
        shown = error_display({"code": "provider_error", "message": "boom", "params": {}})
        self.assertEqual(shown["key"], "error.providerNoStatus")
        self.assertEqual(shown["verbatim"], "boom")
        # The task runner puts the status in params.
        shown = error_display({"code": "provider_error", "message": "m", "params": {"status": 500}})
        self.assertEqual(shown["params"], {"status": 500})

    def test_known_code_is_translated_and_unknown_or_unfilled_is_verbatim(self):
        self.assertEqual(error_display({"code": "chat_archived", "message": "x"}),
                         {"key": "errors.chat_archived", "params": {}})
        self.assertEqual(error_display({"code": "nope", "message": "server text"}),
                         {"key": "", "params": {}, "verbatim": "server text"})
        # errors.unsupported_extension needs {filename}: without it the
        # service text is shown instead.
        self.assertEqual(error_display({"code": "unsupported_extension", "message": "bad"})["verbatim"],
                         "bad")
        self.assertIsNone(error_display(None))


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestScanFolder(unittest.TestCase):

    def test_relative_paths_start_with_the_folder_and_ignored_ones_are_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "build")  # the chosen root is never ignored
            for parts in (("A.kt",), ("sub", "B.kt"), ("build", "C.kt"), ("sub", "notes.txt")):
                path = os.path.join(root, *parts)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write("class X\n")
            entries = composer_module.scan_folder(root)
            names = sorted(e.relative_path for e in entries)
            self.assertEqual(names, ["build/A.kt", "build/build/C.kt", "build/sub/B.kt",
                                     "build/sub/notes.txt"])
            from codeveil.ui_logic import attachments as att

            result = att.classify(entries, [".kt", ".kts"])
            self.assertEqual(sorted(e.name for e in result["candidates"]), ["A.kt", "B.kt"])
            self.assertEqual((result["ignored"], result["unsupported"]), (1, 1))


class BridgeMixin:
    """A ComposerBridge on the test service, with its own app state,
    task runner and event bus."""

    def make_bridge(self):
        gui_app()
        self.translator = Translator("en")
        self.app_state = AppState(self.translator)
        self.tasks = TaskRunner()
        self.events = AppEvents()
        self.recorder = Recorder(self.events)
        ctx = BridgeContext(self.service, self.tasks, self.app_state, self.events)
        self.bridge = ComposerBridge(ctx)
        self.addCleanup(lambda: self.tasks.wait_for_done(5000))
        self.assertTrue(spin_until(lambda: self.bridge.ready))
        return self.bridge

    def files(self, names_and_texts):
        folder = tempfile.mkdtemp(dir=self.base)
        for name, text in names_and_texts:
            path = os.path.join(folder, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
        return folder

    def attach_folder(self, folder):
        ready = []
        self.bridge.selectionReady.connect(lambda: ready.append(True))
        self.bridge.attachFolder(QUrl.fromLocalFile(folder))
        self.assertTrue(spin_until(lambda: ready or self.bridge.error))
        return bool(ready)

    def wait_finished(self, count=1):
        self.assertTrue(spin_until(lambda: len(self.recorder.named("sendFinished")) >= count, 10000))
        return self.recorder.named("sendFinished")[count - 1]


ANDROID_XML = '<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"/>'


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestComposerDraft(BridgeMixin, FakeProviderService):

    def test_initial_state_of_the_draft(self):
        bridge = self.make_bridge()
        self.assertTrue(bridge.isDraft)
        self.assertFalse(bridge.blocked)
        self.assertTrue(bridge.canSend)
        self.assertEqual(bridge.placeholderKey, "compose.placeholderDraft")
        self.assertEqual([o["label"] for o in bridge.modelOptions], ["fake / Model one"])
        self.assertEqual(bridge.modelIndex, 0)
        self.assertEqual(bridge.chosenProvider, "fake")
        self.assertEqual(bridge.reasoningIndex, 0)
        self.assertEqual(bridge.reasoningOptions[0], {"key": "reasoning.default", "params": {}})
        self.assertFalse(bridge.tokens["enabled"])
        self.assertFalse(hasattr(bridge, "profiles"))

    def test_new_chat_starts_with_an_empty_box(self):
        bridge = self.make_bridge()
        bridge.saveSnippet(-1, "PetRepository", "kotlin", "", True, CODE, "", "")
        bridge.text = MESSAGE
        self.events.chatOpened.emit("")
        self.assertEqual(bridge.text, "")
        self.assertEqual(bridge.attachments.count, 0)
        self.assertEqual(bridge.prSkipped, [])

    def test_a_snippet_window_shows_its_code_and_how_it_will_be_sent(self):
        # Owner: the eye of any pending row opens the same window as a
        # pull request file: real code, and the snippet obfuscated.
        bridge = self.make_bridge()
        bridge.saveSnippet(-1, "PetRepository", "kotlin", "", True, CODE, "", "")
        bridge.text = MESSAGE
        data = bridge.pairData(0)
        self.assertTrue(data["plain"])
        self.assertIsNone(data["base"])
        self.assertEqual(data["head"]["code"], CODE)
        self.assertIn("PetRepository", data["name"])
        got = []
        bridge.pairPreviewReady.connect(lambda index, result: got.append((index, result)))
        bridge.pairPreview(0)
        self.assertTrue(spin_until(lambda: got, 5000))
        index, result = got[0]
        self.assertEqual(index, 0)
        self.assertIsNone(result["error"])
        self.assertEqual(len(result["segments"]), 1)
        text = result["segments"][0]["text"]
        for name in REAL_NAMES:
            self.assertNotIn(name, text)

    @raw_network_values

    def test_a_file_window_shows_the_obfuscated_text_when_the_send_has_leaks(self):
        # Owner (2026-12-18): with a leak anywhere in the send, the
        # Obfuscated view of every file showed only "leaks detected".
        bridge = self.make_bridge()
        bridge.saveSnippet(-1, "PetRepository", "kotlin", "", True, CODE, "", "")
        bridge.text = "mail a@b.com from 10.0.0.1"
        got = []
        bridge.pairPreviewReady.connect(lambda index, result: got.append((index, result)))
        bridge.pairPreview(0)
        self.assertTrue(spin_until(lambda: got, 5000))
        _index, result = got[0]
        self.assertIsNone(result["error"])
        self.assertEqual(len(result["segments"]), 1)
        self.assertTrue(result["segments"][0]["text"])

    def test_nothing_to_send_shows_a_notice(self):
        bridge = self.make_bridge()
        bridge.send()
        self.assertEqual(bridge.error, {"key": "send.nothing", "params": {}})
        self.assertEqual(self.fake.received, [])
        # It goes away as soon as there is something to send.
        bridge.text = "h"
        self.assertIsNone(bridge.error)

    def test_nothing_to_send_notice_goes_when_a_snippet_is_added(self):
        bridge = self.make_bridge()
        bridge.send()
        self.assertIsNotNone(bridge.error)
        bridge.saveSnippet(-1, "PetRepository", "kotlin", "", True, CODE, "", "")
        self.assertIsNone(bridge.error)

    def test_draft_send_creates_and_opens_the_chat(self):
        bridge = self.make_bridge()
        result = bridge.saveSnippet(-1, "PetRepository", "kotlin", "", True, CODE, "", "")
        self.assertEqual(result, {})
        self.assertEqual(bridge.attachments.count, 1)
        bridge.text = MESSAGE
        bridge.send()
        # The box empties right away and the timeline gets the text.
        self.assertEqual(bridge.text, "")
        self.assertEqual(bridge.attachments.count, 0)
        self.assertTrue(bridge.busy)
        self.assertFalse(bridge.canSend)
        self.assertEqual(self.recorder.named("sendStartedWithText"),
                         [("", MESSAGE, {"fragments": ["PetRepository.kt"],
                                         "send_key": bridge._chat_key})])
        self.assertEqual(self.recorder.named("sendStarted"), [("",)])
        started = [name for name, _ in self.recorder.seen if name.startswith("sendStarted")]
        self.assertEqual(started, ["sendStarted", "sendStartedWithText"])
        chat_id, result = self.wait_finished()
        self.assertEqual(chat_id, "")
        self.assertTrue(result["ok"], result)
        new_id = result["chat_id"]
        self.assertTrue(new_id)
        self.assertEqual(self.app_state.openChatId, new_id)
        self.assertIn((new_id,), self.recorder.named("chatOpened"))
        self.assertTrue(self.recorder.named("chatsChanged"))
        self.assertFalse(bridge.busy)
        # The created chat loads: no longer a draft.
        self.assertTrue(spin_until(lambda: not bridge.isDraft))
        self.assertEqual(bridge.placeholderKey, "compose.placeholderChat")
        raw = self.fake.received[0]["raw"]
        for name in REAL_NAMES:
            self.assertNotIn(name, raw)
        # What the send carried was built while it ran, for the Review tab.
        self.assertTrue(spin_until(lambda: self.recorder.named("sendPreviewed")))
        previewed_id, previewed = self.recorder.named("sendPreviewed")[0]
        self.assertEqual(previewed_id, "")
        sent = self.fake.received[0]["body"]["messages"][-1]["content"]
        self.assertEqual(previewed["messages"][-1]["content"], sent)

    def test_only_base_name_and_code_travel(self):
        bridge = self.make_bridge()
        folder = self.files([("app/src/PetRepository.kt", CODE), ("app/build/Gen.kt", "class G"),
                             ("README.md", "x")])
        self.assertTrue(self.attach_folder(folder))
        rows = bridge.selection.items()
        self.assertEqual([r["name"] for r in rows], ["PetRepository.kt"])
        self.assertEqual(rows[0]["location"], os.path.basename(folder) + "/app/src")
        self.assertTrue(rows[0]["checked"])
        self.assertIn("Other extensions: 1", self.translator.tr(
            bridge.selectionSummary["key"], bridge.selectionSummary["params"]))
        self.assertTrue(bridge.selectionCanAdd)
        self.assertTrue(bridge.addSelection())
        self.assertEqual(bridge.selection.count, 0)
        chip = bridge.attachments.items()[0]
        self.assertEqual((chip["name"], chip["kind"], chip["range"]), ("PetRepository.kt", "file", ""))
        bridge.text = MESSAGE
        bridge.send()
        _, result = self.wait_finished()
        self.assertTrue(result["ok"], result)
        raw = self.fake.received[0]["raw"]
        for secret in (folder, folder.replace("\\", "/"), "app/src", os.path.basename(self.base)):
            self.assertNotIn(secret, raw)
        self.assertNotIn(folder, json.dumps(self.recorder.seen, default=str))

    def test_files_dialog_rows_names_and_check_all(self):
        bridge = self.make_bridge()
        folder = self.files([("A.kt", "class A\n"), ("b/A.kt", "class B\n")])
        self.assertTrue(self.attach_folder(folder))
        rows = bridge.selection.items()
        top = os.path.basename(folder)
        self.assertEqual([r["name"] for r in rows], ["A.kt", "A.kt"])
        # The same name in two folders is fine: each one shows its folder.
        self.assertEqual([r["notices"] for r in rows], [
            [{"key": "attach.shownAs", "params": {"name": top + "/A.kt"}}],
            [{"key": "attach.shownAs", "params": {"name": "b/A.kt"}}]])
        self.assertEqual([r["error"] for r in rows], [None, None])
        self.assertTrue(bridge.selectionCanAdd)
        # A rename wins: unique names show no folder.
        bridge.setRowName(1, "B.kt")
        self.assertTrue(bridge.selectionCanAdd)
        self.assertEqual([r["notices"] for r in bridge.selection.items()], [[], []])
        bridge.checkAll(False)
        self.assertEqual(bridge.selectionBlocker, {"key": "attach.checkOne", "params": {}})
        bridge.setRowChecked(0, True)
        self.assertTrue(bridge.addSelection())
        self.assertEqual([c["name"] for c in bridge.attachments.items()], ["A.kt"])

    def test_attach_files_without_supported_ones_shows_an_error(self):
        bridge = self.make_bridge()
        folder = self.files([("notes.txt", "hello")])
        bridge.attachFiles([QUrl.fromLocalFile(os.path.join(folder, "notes.txt"))])
        self.assertTrue(spin_until(lambda: bridge.error is not None))
        self.assertEqual(bridge.error["key"], "attach.noneSupported")
        self.assertFalse(bridge.scanning)

    def test_range_of_an_attached_file(self):
        bridge = self.make_bridge()
        folder = self.files([("Big.kt", LINES)])
        bridge.attachFiles([QUrl.fromLocalFile(os.path.join(folder, "Big.kt")).toString()])
        self.assertTrue(spin_until(lambda: bridge.selection.count == 1))
        self.assertTrue(bridge.addSelection())
        info = bridge.snippetInfo(0)
        self.assertTrue(info["attachment"])
        self.assertEqual(info["note"], {"key": "range.note", "params": {"total": 10}})
        self.assertEqual(bridge.snippetSegment(0, "2", "4"), {"code": "line 2\nline 3\nline 4"})
        self.assertEqual(bridge.snippetSegment(0, "x", "")["error"]["key"], "range.integers")
        self.assertEqual(bridge.snippetSegment(0, "5", "99")["error"]["key"], "range.bounds")
        self.assertEqual(bridge.saveSnippet(0, "Big.kt", "kotlin", "", True, "", "2", "4"), {})
        chip = bridge.attachments.items()[0]
        self.assertEqual((chip["range"], chip["lines"]), ("2-4", 3))
        self.assertEqual(chip["detail"], {"key": "range.lines", "params": {"count": 3}})

    def test_snippet_rules_merge_and_remove(self):
        bridge = self.make_bridge()
        self.assertEqual(bridge.saveSnippet(-1, "", "kotlin", "", True, "x", "", ""),
                         {"error": {"key": "snippet.nameRequired", "params": {}}})
        self.assertEqual(bridge.saveSnippet(-1, "Foo.py", "kotlin", "", True, "x", "", "")["error"]["key"],
                         "snippet.onlyExtensions")
        self.assertEqual(bridge.saveSnippet(-1, "Foo", "kotlin", "", True, "class A", "", ""), {})
        self.assertEqual(bridge.saveSnippet(-1, "foo.kt", "kotlin", "", True, "class B", "", ""), {})
        self.assertEqual(bridge.attachments.count, 1)
        self.assertEqual(bridge.snippetInfo(0)["code"], "class A\n\nclass B")
        bridge.removeAttachment(0)
        self.assertEqual(bridge.attachments.count, 0)

    def test_context_panel_opens_and_clears_attachments(self):
        bridge = self.make_bridge()
        requested = []
        bridge.snippetRequested.connect(requested.append)
        self.assertEqual(bridge.saveSnippet(-1, "A", "kotlin", "", True, "class A", "", ""), {})
        self.assertEqual(bridge.saveSnippet(-1, "B", "kotlin", "", True, "class B", "", ""), {})
        bridge.openAttachment(1)
        bridge.openAttachment(5)  # out of range: nothing
        self.assertEqual(requested, [1])
        bridge.clearAttachments()
        self.assertEqual(bridge.attachments.count, 0)
        bridge.clearAttachments()  # already empty: no error
        self.assertEqual(bridge.attachments.count, 0)

    def test_suggests_names_of_the_attached_snippets(self):
        bridge = self.make_bridge()
        code = ("class ServiceDeskAPI {\n"
                "    fun retrieveDeskInfo(id: String): String = id\n}\n")
        self.assertEqual(bridge.saveSnippet(-1, "ServiceDeskAPI", "kotlin", "", True, code, "", ""), {})
        text = "why does retrieve desk"
        self.assertEqual(bridge.suggestNames(text, len(text)),
                         {"start": 9, "items": ["retrieveDeskInfo"]})
        self.assertEqual(bridge.suggestNames("see service", 11)["items"], ["ServiceDeskAPI"])
        bridge.removeAttachment(0)
        self.assertEqual(bridge.suggestNames(text, len(text))["items"], [])

    def test_any_supported_extension_in_one_chat(self):
        bridge = self.make_bridge()
        self.assertEqual(bridge.saveSnippet(-1, "A", "kotlin", "", True, "class A", "", ""), {})
        self.assertEqual(bridge.saveSnippet(-1, "B.swift", "", "", True, "class B {}", "", ""), {})
        self.assertEqual(bridge.saveSnippet(-1, "c.xml", "xml", "", True, ANDROID_XML, "", ""), {})
        self.assertEqual([c["name"] for c in bridge.attachments.items()], ["A.kt", "B.swift", "c.xml"])
        self.assertIsNone(bridge.notice)
        # The file filter offers every supported extension, the used ones first.
        self.assertEqual(set(bridge.extensions[:3]), {".kt", ".swift", ".xml"})
        self.assertIn(".java", bridge.extensions[3:])

    def test_new_snippet_in_a_new_chat_has_no_language(self):
        bridge = self.make_bridge()
        info = bridge.snippetInfo(-1)
        self.assertTrue(info["isNew"])
        self.assertEqual(info["languageIndex"], -1)
        self.assertEqual(info["divider"], -1)
        ids = [item["id"] for item in info["languages"]]
        self.assertEqual(ids, sorted(ids))
        self.assertEqual(info["languages"][ids.index("kotlin")]["variants"], [])
        xml = info["languages"][ids.index("xml")]
        self.assertEqual([v["id"] for v in xml["variants"]], ["", "android"])
        self.assertEqual(xml["nameKey"], "language.xml")
        self.assertFalse(info["locked"])
        self.assertFalse(info["large"])

    def test_new_snippet_preselects_the_last_language_used_in_the_chat(self):
        bridge = self.make_bridge()
        bridge.saveSnippet(-1, "a.xml", "xml", "", True, "<a/>", "", "")
        bridge.saveSnippet(-1, "B", "kotlin", "", True, "class B", "", "")
        bridge.saveSnippet(-1, "C", "kotlin", "", True, "class C", "", "")
        info = bridge.snippetInfo(-1)
        ids = [item["id"] for item in info["languages"]]
        self.assertEqual(ids[info["languageIndex"]], "kotlin")
        # Used languages first (most used on top), a divider, the rest alphabetical.
        self.assertEqual(ids[:2], ["kotlin", "xml"])
        self.assertEqual(info["divider"], 2)
        self.assertEqual(ids[2:], sorted(ids[2:]))
        # Editing a snippet keeps its own language.
        edit = bridge.snippetInfo(0)
        self.assertEqual(ids[edit["languageIndex"]], "xml")

    def test_name_and_language_stay_in_sync(self):
        bridge = self.make_bridge()
        self.assertEqual(bridge.languageForName("Main.swift"), "swift")
        self.assertEqual(bridge.languageForName("Main"), "")
        self.assertEqual(bridge.languageForName("notes.txt"), "")
        self.assertEqual(bridge.renameForLanguage("Main.kt", "xml"), "Main.xml")
        self.assertEqual(bridge.renameForLanguage("Main", "xml"), "Main")

    def test_variant_detection_sets_auto_and_stops_after_a_manual_choice(self):
        bridge = self.make_bridge()
        state = bridge.variantState("xml", ANDROID_XML, False, "")
        self.assertEqual(state, {"variant": "android", "auto": True, "glow": True})
        self.assertEqual(bridge.variantState("xml", ANDROID_XML, True, ""),
                         {"variant": "", "auto": False, "glow": False})
        self.assertEqual(bridge.variantState("kotlin", ANDROID_XML, False, "")["variant"], "")
        # Saved as detected: the chip shows the variant and the "auto" tag.
        bridge.saveSnippet(-1, "main", "xml", "android", True, ANDROID_XML, "", "")
        chip = bridge.attachments.items()[0]
        self.assertTrue(chip["auto"])
        self.assertEqual(chip["pill"]["key"], "attachment.pillVariant")
        info = bridge.snippetInfo(0)
        self.assertEqual((info["variant"], info["variantAuto"], info["variantTouched"]),
                         ("android", True, False))
        # The user chose it: final, no tag, no detection when edited again.
        bridge.saveSnippet(0, "main.xml", "xml", "", False, ANDROID_XML, "", "")
        chip = bridge.attachments.items()[0]
        self.assertFalse(chip["auto"])
        self.assertEqual(chip["pill"]["key"], "attachment.pill")
        self.assertTrue(bridge.snippetInfo(0)["variantTouched"])

    def test_attached_file_has_a_locked_language_and_a_detected_variant(self):
        bridge = self.make_bridge()
        folder = self.files([("activity_main.xml", ANDROID_XML + "\n")])
        bridge.attachFiles([QUrl.fromLocalFile(os.path.join(folder, "activity_main.xml"))])
        self.assertTrue(spin_until(lambda: bridge.selection.count == 1))
        self.assertTrue(bridge.addSelection())
        chip = bridge.attachments.items()[0]
        self.assertEqual(chip["kind"], "file")
        self.assertTrue(chip["auto"])
        self.assertEqual(chip["pill"], {"key": "attachment.pillVariant", "params": {
            "name": "activity_main.xml", "language": {"key": "language.xml", "params": {}},
            "variant": {"key": "variant.xml.android", "params": {}}}})
        info = bridge.snippetInfo(0)
        self.assertTrue(info["locked"])
        self.assertTrue(info["attachment"])
        self.assertEqual(info["languages"][info["languageIndex"]]["id"], "xml")
        self.assertEqual(info["variant"], "android")
        # Only the variant changes; the language stays the extension's.
        self.assertEqual(bridge.saveSnippet(0, "activity_main.xml", "kotlin", "", False, "", "", ""), {})
        chip = bridge.attachments.items()[0]
        self.assertEqual(chip["name"], "activity_main.xml")
        self.assertFalse(chip["auto"])
        payload = bridge._snapshot()["fragments"][0]
        self.assertEqual(payload["variant"], "")
        self.assertNotIn("full", payload)

    def test_large_attached_file_uses_the_line_view(self):
        bridge = self.make_bridge()
        big = "".join("line %d\n" % n for n in range(1, 2502))
        folder = self.files([("Big.kt", big)])
        bridge.attachFiles([QUrl.fromLocalFile(os.path.join(folder, "Big.kt"))])
        self.assertTrue(spin_until(lambda: bridge.selection.count == 1))
        bridge.setRowChecked(0, True)  # large files start unchecked
        self.assertTrue(bridge.addSelection())
        info = bridge.snippetInfo(0)
        self.assertTrue(info["large"])
        self.assertEqual(info["code"], "")
        lines = bridge.codeLines
        self.assertEqual(lines.count, 2501)
        names = {bytes(v).decode(): k for k, v in lines.roleNames().items()}
        self.assertEqual(lines.data(lines.index(2499, 0), names["text"]), "line 2500")
        self.assertEqual(lines.data(lines.index(2499, 0), names["number"]), 2500)
        # The range preview goes to the same view, numbered from the range start.
        self.assertEqual(bridge.snippetSegment(0, "10", "12"), {"large": True})
        self.assertEqual(lines.count, 3)
        self.assertEqual(lines.data(lines.index(0, 0), names["number"]), 10)
        self.assertEqual(lines.data(lines.index(0, 0), names["text"]), "line 10")
        self.assertEqual(bridge.saveSnippet(0, "Big.kt", "kotlin", "", True, "", "10", "12"), {})
        self.assertEqual(bridge.attachments.items()[0]["range"], "10-12")
        # A small snippet: the text view again.
        bridge.saveSnippet(-1, "Small", "kotlin", "", True, "class S", "", "")
        self.assertFalse(bridge.snippetInfo(1)["large"])
        self.assertEqual(lines.count, 0)

    def test_large_file_is_checked_one_by_one_never_by_check_all(self):
        bridge = self.make_bridge()
        folder = self.files([("Big.kt", BIG), ("Small.kt", "class S\n")])
        self.assertTrue(self.attach_folder(folder))
        self.assertEqual(checked_rows(bridge), [False, True])
        self.assertEqual(bridge.selection.items()[0]["notices"][0]["key"], "attach.large")
        bridge.checkAll(True)
        self.assertEqual(checked_rows(bridge), [False, True])
        bridge.setRowChecked(0, True)
        self.assertEqual(checked_rows(bridge), [True, True])
        self.assertEqual(bridge.selectionStatus["params"]["checked"], 2)
        bridge.setRowChecked(0, False)
        self.assertEqual(checked_rows(bridge), [False, True])
        self.assertEqual(bridge.selectionStatus["params"]["checked"], 1)
        bridge.setRowChecked(0, True)
        bridge.checkAll(False)
        self.assertEqual(checked_rows(bridge), [False, False])
        self.assertEqual(bridge.selectionStatus["params"]["checked"], 0)

    def test_images_block_the_send(self):
        bridge = self.make_bridge()
        folder = self.files([("shot.png", "not really a png")])
        bridge.attachImages([QUrl.fromLocalFile(os.path.join(folder, "shot.png"))])
        self.assertEqual(bridge.attachments.items()[0]["kind"], "image")
        self.assertEqual(bridge.error, {"key": "images.notSent", "params": {}})
        bridge.text = "hello"
        bridge.send()
        self.assertEqual(bridge.error, {"key": "images.notSent", "params": {}})
        self.assertEqual(self.recorder.named("sendStarted"), [])
        bridge.removeAttachment(0)
        self.assertIsNone(bridge.error)
        bridge.attachImages([QUrl.fromLocalFile(os.path.join(folder, "shot.png"))])
        bridge.clearAttachments()
        self.assertIsNone(bridge.error)

    def test_review_then_send_the_reviewed_payload(self):
        bridge = self.make_bridge()
        bridge.saveSnippet(-1, "PetRepository", "kotlin", "", True, CODE, "", "")
        bridge.text = MESSAGE
        bridge.review()
        self.assertTrue(bridge.reviewing)
        self.assertTrue(spin_until(lambda: self.recorder.named("previewReady")))
        preview = self.recorder.named("previewReady")[0][0]
        self.assertTrue(preview["ok"], preview)
        self.assertIn("Cls1", preview["markdown"])
        self.assertTrue(self.app_state.panelOpen)
        self.assertEqual(self.app_state.contextTab, "review")
        self.assertEqual(self.fake.received, [])
        # Text typed after the review stays in the box; the reviewed one goes.
        bridge.text = MESSAGE + " (edited)"
        bridge.sendReviewed(False)
        self.assertEqual(bridge.text, MESSAGE + " (edited)")
        _, result = self.wait_finished()
        self.assertTrue(result["ok"], result)
        self.assertIn("Cls1", self.fake.received[0]["raw"])
        self.assertNotIn("(edited)", self.fake.received[0]["raw"])

    def test_first_obfuscated_sends_go_through_the_review(self):
        bridge = self.make_bridge()
        self.assertEqual((bridge.reviewGate["remaining"], bridge.reviewGate["locked"]), (3, True))
        bridge.saveSnippet(-1, "PetRepository", "kotlin", "", True, CODE, "", "")
        bridge.text = MESSAGE
        bridge.sendOrReview()
        self.assertTrue(spin_until(lambda: self.recorder.named("previewReady")))
        self.assertEqual(self.recorder.named("sendStarted"), [])
        bridge.sendReviewed(False)
        _, result = self.wait_finished()
        self.assertTrue(result["ok"], result)
        self.assertEqual(bridge.reviewGate["remaining"], 2)
        # Still locked: it cannot be turned off yet.
        bridge.setAlwaysReview(False)
        self.assertTrue(bridge.reviewGate["always"])
        from codeveil import review_gate
        for _ in range(2):
            review_gate.record_send(self.service.home)
        bridge.setAlwaysReview(False)
        self.assertFalse(bridge.reviewGate["always"])
        bridge.text = "And now?"
        bridge.sendOrReview()
        self.wait_finished(2)
        self.assertEqual(len(self.recorder.named("previewReady")), 1)

    def test_review_uses_the_ui_language_for_the_system_instructions(self):
        bridge = self.make_bridge()
        self.app_state.language = "es"
        bridge.saveSnippet(-1, "PetRepository", "kotlin", "", True, CODE, "", "")
        bridge.text = MESSAGE
        bridge.review()
        self.assertTrue(spin_until(lambda: self.recorder.named("previewReady")))
        preview = self.recorder.named("previewReady")[0][0]
        self.assertIn("Eres un asistente", preview["system"])

    def test_ctrl_enter_from_elsewhere_reviews(self):
        bridge = self.make_bridge()
        bridge.text = MESSAGE
        self.events.reviewRequested.emit()
        self.assertTrue(spin_until(lambda: self.recorder.named("previewReady")))


PASTED = (
    "class OrderService(private val store: OrderStore) {\n"
    "    fun open(owner: String): List<Order> {\n"
    '        val note = "internal-orders-note"\n'
    "        return store.all().filter { it.owner == owner }\n"
    "    }\n"
    "}"
)


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestComposerPastedCode(BridgeMixin, FakeProviderService):

    def test_pasted_code_gets_an_offer_and_prose_does_not(self):
        bridge = self.make_bridge()
        self.assertEqual(bridge.pastedCode("Please check the login flow when there is no session.", 0), {})
        offer = bridge.pastedCode("Look:\n" + PASTED, 10)
        self.assertEqual(offer["segment"], PASTED)
        self.assertEqual(offer["hint"], 10 + len("Look:\n"))
        self.assertEqual(offer["code"], PASTED)
        self.assertEqual(offer["languageId"], "kotlin")
        self.assertEqual(offer["languageNameKey"], "language.kotlin")
        self.assertEqual(offer["name"], "OrderService.kt")
        # A name already in the box gets a number.
        bridge.saveSnippet(-1, "OrderService", "kotlin", "", True, "class A", "", "")
        self.assertEqual(bridge.pastedCode(PASTED, 0)["name"], "OrderService2.kt")

    def test_saving_the_snippet_takes_the_code_out_of_the_message(self):
        bridge = self.make_bridge()
        bridge.text = "Why is this empty?\n\n" + PASTED + "\n\nThanks"
        offer = bridge.pastedCode(bridge.text, 0)
        replaced = []
        bridge.textReplaced.connect(replaced.append)
        self.assertEqual(bridge.saveSnippet(-1, offer["name"], offer["languageId"], "", True,
                                            offer["code"], "", ""), {})
        bridge.takeCode(offer["segment"], offer["hint"])
        self.assertEqual(bridge.text, "Why is this empty?\n\nThanks")
        self.assertEqual(replaced, ["Why is this empty?\n\nThanks"])
        self.assertEqual(bridge.attachments.count, 1)
        bridge.sendReviewed(False)  # nothing reviewed: no-op
        bridge.send()
        _, result = self.wait_finished()
        self.assertTrue(result["ok"], result)
        raw = self.fake.received[0]["raw"]
        # As a snippet, strings and plain names are obfuscated too.
        for real in ("OrderService", "internal-orders-note", "owner", "store"):
            self.assertNotIn(real, raw)

    def test_code_left_in_the_message_never_goes_straight_to_the_model(self):
        bridge = self.make_bridge()
        offers = []
        bridge.codeFound.connect(offers.append)
        bridge.text = "Why is this empty?\n" + PASTED
        bridge.send()
        # The Review instead of a send, with a notice and the offer again.
        self.assertTrue(spin_until(lambda: self.recorder.named("previewReady")))
        self.assertEqual(self.recorder.named("sendStarted"), [])
        self.assertEqual(self.fake.received, [])
        self.assertEqual(bridge.notice, {"key": "compose.codeInMessage", "params": {}})
        self.assertEqual([offer["segment"] for offer in offers], [PASTED])
        # Sending from the Review is the user's choice after seeing it.
        bridge.sendReviewed(False)
        _, result = self.wait_finished()
        self.assertTrue(result["ok"], result)

    def test_messages_without_code_still_send_directly(self):
        bridge = self.make_bridge()
        bridge.text = "Please check the login flow (the new one)\nand the logout too\nthanks"
        bridge.send()
        _, result = self.wait_finished()
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.recorder.named("previewReady"), [])


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestComposerChat(BridgeMixin, FakeProviderService):

    def open_chat(self):
        chat = self.create_chat()
        self.app_state.setOpenChatId(chat["id"])
        self.assertTrue(spin_until(lambda: not self.bridge.isDraft))
        return chat

    def test_failed_send_restores_text_and_snippets_with_the_provider_error(self):
        self.fake.mode = "500"
        bridge = self.make_bridge()
        chat = self.open_chat()
        bridge.saveSnippet(-1, "PetRepository", "kotlin", "", True, CODE, "", "")
        bridge.text = MESSAGE
        replaced = []
        bridge.textReplaced.connect(replaced.append)
        bridge.send()
        self.assertEqual(replaced, [""])
        chat_id, result = self.wait_finished()
        self.assertEqual(chat_id, chat["id"])
        self.assertFalse(result["ok"])
        self.assertEqual(bridge.text, MESSAGE)
        self.assertEqual(replaced[-1], MESSAGE)
        self.assertEqual([c["name"] for c in bridge.attachments.items()], ["PetRepository.kt"])
        self.assertEqual(bridge.error["key"], "error.provider")
        self.assertEqual(bridge.error["params"], {"status": 500})
        self.assertIn("internal detail", bridge.error["verbatim"])
        self.assertTrue(bridge.canSend)
        self.assertIs(result["retryable"], True)

    def fail_one_send(self, with_snippet=True):
        """A failed send in an open chat; returns the bridge and the chat."""
        self.fake.mode = "500"
        bridge = self.make_bridge()
        chat = self.open_chat()
        if with_snippet:
            bridge.saveSnippet(-1, "PetRepository", "kotlin", "", True, CODE, "", "")
        bridge.text = MESSAGE
        bridge.send()
        self.wait_finished()
        self.assertEqual(bridge.text, MESSAGE)
        return bridge, chat

    def test_retry_sends_the_same_message_and_snippets_without_duplicating_the_box(self):
        bridge, chat = self.fail_one_send()
        self.fake.mode = "ok"
        replaced = []
        bridge.textReplaced.connect(replaced.append)
        bridge.retryFailed()
        # The restored copy left the box; the send started again.
        self.assertEqual(bridge.text, "")
        self.assertEqual(bridge.attachments.items(), [])
        self.assertEqual(len(self.recorder.named("sendStarted")), 2)
        started = self.recorder.named("sendStartedWithText")[-1]
        self.assertEqual((started[0], started[1], list(started[2]["fragments"])),
                         (chat["id"], MESSAGE, ["PetRepository.kt"]))
        self.wait_finished(2)
        self.assertTrue(self.recorder.named("sendFinished")[-1][1]["ok"])
        # The provider got the same request twice (same message, snippet, model).
        self.assertEqual(len(self.fake.received), 2)
        self.assertEqual(self.fake.received[0]["raw"], self.fake.received[1]["raw"])
        # A second Retry has nothing to resend.
        bridge.retryFailed()
        self.assertEqual(len(self.recorder.named("sendStarted")), 2)

    def test_retry_keeps_what_was_written_after_the_failure(self):
        bridge, _chat = self.fail_one_send(with_snippet=False)
        bridge.text = MESSAGE + "\n\nsomething new"
        self.fake.mode = "ok"
        bridge.retryFailed()
        self.assertEqual(bridge.text, "something new")
        self.wait_finished(2)

    def test_retry_failing_again_leaves_a_new_failed_record(self):
        bridge, _chat = self.fail_one_send()
        bridge.retryFailed()
        self.wait_finished(2)
        self.assertEqual(bridge.text, MESSAGE)
        self.assertEqual(len(bridge.attachments.items()), 1)
        self.fake.mode = "ok"
        bridge.retryFailed()
        self.wait_finished(3)
        self.assertTrue(self.recorder.named("sendFinished")[-1][1]["ok"])

    def test_edit_dismisses_the_bubble_and_keeps_one_copy_in_the_box(self):
        bridge, chat = self.fail_one_send()
        dismissed = []
        self.events.failedSendDismissed.connect(dismissed.append)
        bridge.editFailed()
        self.assertEqual(dismissed, [chat["id"]])
        self.assertEqual(bridge.text, MESSAGE)
        self.assertEqual(len(bridge.attachments.items()), 1)
        # Nothing left to retry.
        bridge.retryFailed()
        self.assertEqual(len(self.recorder.named("sendStarted")), 1)

    def fail_after_switching(self):
        """A send of chat A that fails while chat B is open, with text
        typed in B. Returns the bridge, chat A and chat B."""
        self.fake.mode = "500"
        self.fake.delay = 0.4
        bridge = self.make_bridge()
        first = self.open_chat()
        bridge.saveSnippet(-1, "PetRepository", "kotlin", "", True, CODE, "", "")
        bridge.text = MESSAGE
        bridge.send()
        second = self.create_chat()
        self.app_state.setOpenChatId(second["id"])
        self.assertTrue(spin_until(lambda: bridge._chat_key == "chat:" + second["id"]))
        bridge.text = "written in B"
        chat_id, result = self.wait_finished()
        self.assertEqual(chat_id, first["id"])
        self.assertFalse(result["ok"])
        return bridge, first, second

    def test_a_failed_send_of_another_chat_leaves_the_open_box_alone(self):
        bridge, _first, _second = self.fail_after_switching()
        self.assertEqual(bridge.text, "written in B")
        self.assertEqual(bridge.attachments.items(), [])
        self.assertIsNone(bridge.error)
        # B has no failed send of its own.
        bridge.editFailed()
        self.assertEqual(bridge.text, "written in B")
        self.assertEqual(bridge.attachments.items(), [])

    def test_edit_after_going_back_brings_the_failed_send_back(self):
        bridge, first, _second = self.fail_after_switching()
        self.app_state.setOpenChatId(first["id"])
        self.assertTrue(spin_until(lambda: bridge._chat_key == "chat:" + first["id"]))
        bridge.editFailed()
        self.assertTrue(bridge.text.startswith(MESSAGE), bridge.text)
        self.assertEqual([c["name"] for c in bridge.attachments.items()], ["PetRepository.kt"])

    def test_retry_after_going_back_resends_the_snippets(self):
        bridge, first, _second = self.fail_after_switching()
        self.app_state.setOpenChatId(first["id"])
        self.assertTrue(spin_until(lambda: bridge._chat_key == "chat:" + first["id"]))
        box = bridge.text
        self.fake.mode = "ok"
        self.fake.delay = 0
        bridge.retryFailed()
        # Nothing was in this box to take out: it stays as it was.
        self.assertEqual(bridge.text, box)
        started = self.recorder.named("sendStartedWithText")[-1]
        self.assertEqual((started[0], started[1], list(started[2]["fragments"])),
                         (first["id"], MESSAGE, ["PetRepository.kt"]))
        self.wait_finished(2)
        self.assertTrue(self.recorder.named("sendFinished")[-1][1]["ok"])
        self.assertEqual(self.fake.received[0]["raw"], self.fake.received[1]["raw"])

    def test_edit_puts_the_message_and_snippets_back_when_the_box_was_emptied(self):
        bridge, _chat = self.fail_one_send()
        bridge.text = ""
        bridge.removeAttachment(0)
        self.assertEqual(bridge.attachments.items(), [])
        bridge.editFailed()
        self.assertEqual(bridge.text, MESSAGE)
        self.assertEqual([c["name"] for c in bridge.attachments.items()], ["PetRepository.kt"])

    def test_one_send_at_a_time_per_chat(self):
        self.fake.delay = 0.4
        bridge = self.make_bridge()
        self.open_chat()
        bridge.text = MESSAGE
        bridge.send()
        bridge.text = MESSAGE
        bridge.send()
        bridge.review()
        self.wait_finished()
        time.sleep(0.1)
        spin_until(lambda: False, 200)
        self.assertEqual(len(self.fake.received), 1)
        self.assertEqual(len(self.recorder.named("sendStarted")), 1)
        self.assertEqual(self.recorder.named("previewReady"), [])

    def test_same_name_files_get_folder_labels_and_keep_their_blocks(self):
        bridge = self.make_bridge()
        chat = self.open_chat()
        groups_code = "package com.acme.groups.adapter\n\nclass ItemDiffCallback\n"
        stages_code = "package com.acme.stages.adapter\n\nclass ItemDiffCallback\n"
        folder = self.files([("groups/adapter/ItemDiffCallback.kt", groups_code),
                             ("stages/adapter/ItemDiffCallback.kt", stages_code)])
        self.assertTrue(self.attach_folder(folder))
        self.assertTrue(bridge.selectionCanAdd)
        self.assertTrue(bridge.addSelection())
        names = ["groups/adapter/ItemDiffCallback.kt", "stages/adapter/ItemDiffCallback.kt"]
        self.assertEqual([c["name"] for c in bridge.attachments.items()], names)
        bridge.text = "compare them"
        bridge.send()
        _, result = self.wait_finished()
        self.assertTrue(result["ok"], result)
        raw = self.fake.received[0]["raw"]
        for secret in ("groups/adapter", "stages/adapter", "acme", "ItemDiffCallback",
                       folder.replace("\\", "/")):
            self.assertNotIn(secret, raw)
        started = self.recorder.named("sendStartedWithText")[0][2]
        self.assertEqual(started["fragments"], names)
        self.assertTrue(spin_until(lambda: len(bridge._chat.get("blocks") or []) == 2))
        # Attaching one of them again lands on its block.
        self.assertTrue(self.attach_folder(os.path.join(folder, "stages")))
        self.assertTrue(bridge.addSelection())
        self.assertEqual([c["name"] for c in bridge.attachments.items()], names[1:])
        bridge.text = "again"
        bridge.send()
        _, result = self.wait_finished(2)
        self.assertTrue(result["ok"], result)
        blocks = self.read_chat(chat["id"])["blocks"]
        self.assertEqual([(b["label"], len(b["versions"])) for b in blocks],
                         [("groups/adapter", 1), ("stages/adapter", 1)])
        self.assertIn("Unchanged since the previous submission",
                      self.fake.received[1]["body"]["messages"][-1]["content"])

    def test_reasoning_of_a_created_chat_is_saved(self):
        bridge = self.make_bridge()
        chat = self.open_chat()
        bridge.setReasoning(3)
        self.assertEqual(bridge.reasoningIndex, 3)
        self.assertTrue(spin_until(lambda: self.read_chat(chat["id"]).get("reasoning_effort") == "high"))

    def test_archived_chat_is_read_only(self):
        bridge = self.make_bridge()
        chat = self.create_chat()
        self.call(self.service.archive, chat["id"])
        self.app_state.setOpenChatId(chat["id"])
        self.assertTrue(spin_until(lambda: bridge.archived))
        self.assertFalse(bridge.canSend)
        self.assertFalse(bridge.inputEnabled)
        self.assertFalse(bridge.reasoningEnabled)
        bridge.text = "hi"
        bridge.send()
        self.assertEqual(self.recorder.named("sendStarted"), [])

    @raw_network_values

    def test_leaks_block_and_keep_everything(self):
        bridge = self.make_bridge()
        self.open_chat()
        leaky = "mail a@b.com from 10.0.0.1"
        bridge.saveSnippet(-1, "PetRepository", "kotlin", "", True, CODE, "", "")
        bridge.text = leaky
        bridge.send()
        _, result = self.wait_finished()
        self.assertFalse(result["ok"])
        self.assertTrue(result["report"]["errors"])
        self.assertEqual(self.fake.received, [])
        self.assertEqual(bridge.text, leaky)
        self.assertEqual(bridge.attachments.count, 1)
        self.assertEqual(bridge.error, {"key": "send.leaks", "params": {
            "error": {"key": "errors.leaks_detected", "params": {}}}})
        # Retry would be rejected again: the bubble offers only Edit.
        self.assertIs(result["retryable"], False)
        bridge.retryFailed()
        self.assertEqual(len(self.recorder.named("sendStarted")), 1)
        self.assertEqual(bridge.text, leaky)
        # Accepting the risk after a review forces it.
        bridge.review()
        self.assertTrue(spin_until(lambda: self.recorder.named("previewReady")))
        bridge.sendReviewed(True)
        _, result = self.wait_finished(2)
        self.assertTrue(result["ok"], result)
        self.assertEqual(len(self.fake.received), 1)

    @raw_network_values

    def test_leaks_error_offers_a_review_that_opens_the_report(self):
        bridge = self.make_bridge()
        self.open_chat()
        self.assertFalse(bridge.errorOffersReview)
        bridge.text = "mail a@b.com from 10.0.0.1"
        bridge.send()
        self.wait_finished()
        self.assertEqual(bridge.error["key"], "send.leaks")
        # Owner (2026-12-18): the leak report opens by itself, so its list
        # says where each leak is and the file rows open; the error stays.
        self.assertTrue(spin_until(lambda: self.recorder.named("previewReady")))
        preview = self.recorder.named("previewReady")[-1][0]
        self.assertTrue(preview["report"]["errors"])
        self.assertTrue(preview["leaks"])
        self.assertTrue(self.app_state.panelOpen)
        self.assertEqual(bridge.error["key"], "send.leaks")
        self.assertTrue(spin_until(lambda: bridge.errorOffersReview))
        # The offered review runs again on demand and clears the error.
        bridge.review()
        self.assertFalse(bridge.errorOffersReview)
        self.assertTrue(spin_until(lambda: len(self.recorder.named("previewReady")) == 2))
        # ...and the user can still decide to send anyway.
        bridge.sendReviewed(True)
        _, result = self.wait_finished(2)
        self.assertTrue(result["ok"], result)

    def test_other_errors_offer_no_review(self):
        self.fake.mode = "500"
        bridge = self.make_bridge()
        self.open_chat()
        bridge.text = MESSAGE
        bridge.send()
        self.wait_finished()
        self.assertTrue(bridge.error)
        self.assertFalse(bridge.errorOffersReview)

    def review_leaky(self, text="mail a@b.com from 10.0.0.1"):
        bridge = self.make_bridge()
        chat = self.open_chat()
        bridge.text = text
        bridge.review()
        self.assertTrue(spin_until(lambda: self.recorder.named("previewReady")))
        preview = self.recorder.named("previewReady")[-1][0]
        self.assertTrue(preview["report"]["errors"])
        self.assertEqual(preview["chat_id"], chat["id"])
        return bridge, chat

    @raw_network_values

    def test_forced_send_only_covers_the_reviewed_findings(self):
        bridge, _chat = self.review_leaky()
        # The send finds something the review did not show: not forced.
        bridge._reviewed["reviewed_errors"] = bridge._reviewed["reviewed_errors"][:1]
        bridge.sendReviewed(True)
        _, result = self.wait_finished()
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "leaks_detected")
        self.assertIs(result["retryable"], False)
        self.assertEqual(self.fake.received, [])
        self.assertEqual(bridge.error["key"], "send.leaks")

    @raw_network_values

    def test_forced_send_carries_the_reviewed_findings(self):
        bridge, _chat = self.review_leaky()
        self.assertTrue(bridge._reviewed["reviewed_findings"])
        # Same error kinds, but one leaked value was not in the review.
        bridge._reviewed["reviewed_findings"] = bridge._reviewed["reviewed_findings"][1:]
        bridge.sendReviewed(True)
        _, result = self.wait_finished()
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "leaks_detected")
        self.assertEqual(self.fake.received, [])

    @raw_network_values

    def test_retry_of_a_forced_send_is_not_forced(self):
        self.fake.mode = "500"
        bridge, _chat = self.review_leaky()
        bridge.sendReviewed(True)
        _, result = self.wait_finished()
        self.assertFalse(result["ok"])
        self.assertIs(result["retryable"], True)
        self.assertEqual(len(self.fake.received), 1)
        self.fake.mode = "ok"
        bridge.retryFailed()
        _, result = self.wait_finished(2)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "leaks_detected")
        self.assertEqual(len(self.fake.received), 1)

    @raw_network_values

    def test_settings_or_chat_changes_drop_the_review(self):
        bridge, chat = self.review_leaky()
        self.events.settingsChanged.emit()
        bridge.sendReviewed(True)
        self.assertEqual(self.recorder.named("sendStarted"), [])
        bridge.review()
        self.assertTrue(spin_until(lambda: len(self.recorder.named("previewReady")) == 2))
        self.events.chatChanged.emit(chat["id"])
        bridge.sendReviewed(True)
        self.assertEqual(self.recorder.named("sendStarted"), [])
        spin_until(lambda: False, 100)
        self.assertEqual(self.fake.received, [])

    def test_a_preview_finishing_after_a_chat_switch_is_dropped(self):
        bridge = self.make_bridge()
        self.open_chat()
        real_preview = self.service.preview

        def slow_preview(chat_id, body):
            time.sleep(0.3)
            return real_preview(chat_id, body)

        self.service.preview = slow_preview
        bridge.text = MESSAGE
        bridge.review()
        self.app_state.setOpenChatId("")
        self.assertTrue(spin_until(lambda: not bridge.reviewing, 5000))
        self.assertEqual(self.recorder.named("previewReady"), [])
        self.assertIsNone(bridge._reviewed)

    def test_reviewed_send_keeps_the_language_of_the_review(self):
        bridge = self.make_bridge()
        self.open_chat()
        self.app_state.language = "es"
        bridge.text = MESSAGE
        bridge.review()
        self.assertTrue(spin_until(lambda: self.recorder.named("previewReady")))
        self.app_state.language = "en"
        bridge.sendReviewed(False)
        _, result = self.wait_finished()
        self.assertTrue(result["ok"], result)
        self.assertIn("Eres un asistente", self.fake.received[0]["raw"])

    def test_reasoning_picker_is_off_while_sending(self):
        self.fake.delay = 0.4
        bridge = self.make_bridge()
        chat = self.open_chat()
        self.assertTrue(bridge.reasoningEnabled)
        bridge.text = MESSAGE
        bridge.send()
        self.assertFalse(bridge.reasoningEnabled)
        bridge.setReasoning(3)
        self.assertEqual(bridge.reasoningIndex, 0)
        self.wait_finished()
        self.assertTrue(bridge.reasoningEnabled)
        self.assertIsNone(self.read_chat(chat["id"]).get("reasoning_effort"))

    def test_new_chat_during_a_draft_send_keeps_the_new_draft(self):
        self.fake.delay = 0.4
        bridge = self.make_bridge()
        bridge.text = MESSAGE
        bridge.send()
        sent_key = self.recorder.named("sendStartedWithText")[0][2]["send_key"]
        self.events.chatOpened.emit("")
        self.assertTrue(bridge.isDraft)
        self.assertNotEqual(bridge._chat_key, sent_key)
        _, result = self.wait_finished()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["send_key"], sent_key)
        # The created chat is listed but the new draft stays open.
        self.assertEqual(self.app_state.openChatId, "")
        self.assertTrue(bridge.isDraft)
        self.assertTrue(all(args[2]["send_key"] == sent_key
                            for args in self.recorder.named("liveEvent")))


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestComposerEditFork(BridgeMixin, FakeProviderService):
    """Edit a sent message (drop what follows on send) and fork from it."""

    def chat_with_two_sends(self):
        bridge = self.make_bridge()
        chat = self.create_chat()
        self.app_state.setOpenChatId(chat["id"])
        self.assertTrue(spin_until(lambda: not bridge.isDraft))
        bridge.saveSnippet(-1, "PetRepository", "kotlin", "", True, CODE, "", "")
        bridge.text = MESSAGE
        bridge.send()
        self.wait_finished(1)
        bridge.text = "And the tests?"
        bridge.send()
        self.wait_finished(2)
        self.assertTrue(spin_until(lambda: len(bridge._chat.get("turns") or []) == 4))
        return bridge, chat["id"]

    def test_edit_fills_the_box_and_cancel_restores_it(self):
        bridge, _chat_id = self.chat_with_two_sends()
        bridge.text = "half typed"
        bridge.startEdit(1)
        self.assertTrue(spin_until(lambda: bridge.editingTurn == 1))
        self.assertEqual(bridge.editingNumber, 1)
        self.assertEqual(bridge.text, MESSAGE)
        self.assertEqual([c["name"] for c in bridge.attachments.items()], ["PetRepository.kt"])
        bridge.cancelEdit()
        self.assertEqual(bridge.editingTurn, 0)
        self.assertEqual(bridge.text, "half typed")
        self.assertEqual(bridge.attachments.count, 0)

    def test_edit_send_replaces_the_message(self):
        bridge, chat_id = self.chat_with_two_sends()
        bridge.startEdit(3)
        self.assertTrue(spin_until(lambda: bridge.editingTurn == 3))
        bridge.text = "Only the docs."
        bridge.send()
        # The edit bar (and its Cancel) leaves as soon as the send starts.
        self.assertEqual(bridge.editingTurn, 0)
        started = self.recorder.named("sendStartedWithText")[-1]
        self.assertEqual(started[2]["editFrom"], 3)
        _id, result = self.wait_finished(3)
        self.assertTrue(result["ok"], result)
        self.assertEqual(bridge.editingTurn, 0)
        view = self.service.load_chat(chat_id)
        self.assertEqual([t["text"] for t in view["turns"] if t["role"] == "message"],
                         [MESSAGE, "Only the docs."])

    def test_fork_opens_a_draft_that_sends_with_the_history(self):
        bridge, chat_id = self.chat_with_two_sends()
        forks = []
        self.events.forkStarted.connect(lambda *args: forks.append(args))
        bridge.startFork(3)
        self.assertTrue(spin_until(lambda: bridge.forkTitle != ""))
        self.assertTrue(bridge.isDraft)
        self.assertEqual(self.app_state.openChatId, "")
        self.assertEqual(forks, [(chat_id, 3)])
        self.assertEqual(bridge.text, "And the tests?")
        bridge.text = "Another way."
        bridge.send()
        self.assertEqual(bridge.forkTitle, "")
        _id, result = self.wait_finished(3)
        self.assertTrue(result["ok"], result)
        new_id = result["chat_id"]
        self.assertNotEqual(new_id, chat_id)
        fork = self.service.load_chat(new_id)
        self.assertEqual([t["text"] for t in fork["turns"] if t["role"] == "message"],
                         [MESSAGE, "Another way."])
        self.assertEqual(len(self.service.load_chat(chat_id)["turns"]), 4)
        self.assertEqual(bridge.forkTitle, "")

    def test_cancel_fork_goes_back(self):
        bridge, chat_id = self.chat_with_two_sends()
        bridge.startFork(1)
        self.assertTrue(spin_until(lambda: bridge.forkTitle != ""))
        bridge.cancelFork()
        self.assertEqual(self.app_state.openChatId, chat_id)
        self.assertTrue(spin_until(lambda: not bridge.isDraft))
        self.assertEqual(bridge.text, "")


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestComposerLive(BridgeMixin, FakeProviderService):

    def setUp(self):
        super().setUp()
        from test_live import SSEProvider, live_config

        self.fake.close()
        self.fake = SSEProvider()
        self.addCleanup(self.fake.close)
        config = live_config(self.fake)
        config["auto_title"] = False
        self.service.config = config
        put_key(self.home, "fake", KEY, config["providers"][0])

    def test_live_events_are_forwarded_then_the_result(self):
        bridge = self.make_bridge()
        bridge.saveSnippet(-1, "PetRepository", "kotlin", "", True, CODE, "", "")
        bridge.text = MESSAGE
        bridge.send()
        _, result = self.wait_finished()
        self.assertTrue(result["ok"], result)
        kinds = [args[1] for args in self.recorder.named("liveEvent")]
        self.assertIn("reasoning", kinds)
        self.assertIn("text", kinds)
        self.assertEqual(kinds[-1], "done")
        self.assertTrue(all(args[0] == "" for args in self.recorder.named("liveEvent")))
        order = [name for name, _ in self.recorder.seen
                 if name in ("sendStarted", "liveEvent", "sendFinished")]
        self.assertEqual(order[0], "sendStarted")
        self.assertEqual(order[-1], "sendFinished")
        text = "".join(args[2].get("append", "") for args in self.recorder.named("liveEvent")
                       if args[1] == "text")
        self.assertIn("findPets", text)
        # The created chat loads with its token usage.
        self.assertTrue(spin_until(lambda: not bridge.isDraft and bridge.tokens["enabled"]))
        self.assertEqual(bridge.tokens["summary"], "11 / 7")
        self.assertEqual((bridge.tokens["input"], bridge.tokens["output"]), ("11", "7"))
        self.assertEqual(bridge.tokensPopover["total"], "18")

    def test_mid_stream_error_restores_the_box(self):
        from test_live import SSEProvider

        self.fake.close()
        self.fake = SSEProvider(error=True)
        self.addCleanup(self.fake.close)
        from test_live import live_config

        config = live_config(self.fake)
        config["auto_title"] = False
        self.service.config = config
        put_key(self.home, "fake", KEY, config["providers"][0])
        bridge = self.make_bridge()
        bridge.text = MESSAGE
        bridge.send()
        _, result = self.wait_finished()
        self.assertFalse(result["ok"])
        self.assertEqual(bridge.text, MESSAGE)
        self.assertIsNotNone(bridge.error)


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestComposerStartup(BridgeMixin, ServiceHome):

    def test_no_providers_blocks_the_draft(self):
        bridge = self.make_bridge()
        self.assertTrue(bridge.blocked)
        self.assertFalse(bridge.canSend)
        self.assertFalse(bridge.inputEnabled)
        self.assertEqual(bridge.placeholderKey, "compose.placeholderBlocked")
        self.assertEqual(bridge.modelOptions, [])
        self.assertFalse(bridge.reasoningEnabled)

    def test_settings_change_unblocks(self):
        bridge = self.make_bridge()
        fake = FakeProvider()
        self.addCleanup(fake.close)
        self.service.config = config_for(fake)
        put_key(self.home, "fake", KEY, self.service.config["providers"][0])
        self.events.settingsChanged.emit()
        self.assertTrue(spin_until(lambda: not bridge.blocked))
        self.assertTrue(bridge.canSend)


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestCodeLinesModel(unittest.TestCase):
    """Read-only line model of the large-text view."""

    def test_rows_and_lazy_lines(self):
        gui_app()
        from codeveil.desktop.models.code_lines import CodeLinesModel, line_starts

        self.assertEqual(line_starts(""), [])
        self.assertEqual(line_starts("a"), [0])
        self.assertEqual(line_starts("a\n"), [0])
        self.assertEqual(line_starts("a\n\nb"), [0, 2, 3])
        model = CodeLinesModel()
        model.set_text("first\n\nthird\n", first_line=5)
        self.assertEqual(model.rowCount(), 3)
        self.assertEqual(model.count, 3)
        names = {bytes(v).decode(): k for k, v in model.roleNames().items()}
        rows = [(model.data(model.index(i, 0), names["number"]),
                 model.data(model.index(i, 0), names["text"])) for i in range(3)]
        self.assertEqual(rows, [(5, "first"), (6, ""), (7, "third")])
        self.assertIsNone(model.data(model.index(3, 0), names["text"]))
        model.clear()
        self.assertEqual(model.rowCount(), 0)


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestLeaksReviewButtonQml(QmlCase, FakeProviderService):
    """A send blocked for leaks shows a Review button next to the error;
    clicking it opens the leak report in the right panel."""

    @raw_network_values

    def test_button_appears_and_opens_the_report(self):
        self.open_window()
        composer = self.shell.bridges["composer"]
        self.assertTrue(spin_until(lambda: composer.ready))
        found = WINDOW_FIND + "return inWindow(contentItem, 'leaksReviewButton') !== null"
        self.assertFalse(self.js(found))
        previews = []
        self.shell.events.previewReady.connect(lambda result: previews.append(result))
        composer.text = "mail a@b.com from 10.0.0.1"
        composer.send()
        self.assertTrue(self.wait_for(found, 10000))
        label = WINDOW_FIND + "return inWindow(contentItem, 'leaksReviewButton').text"
        self.assertEqual(self.js(label), "Review")
        # The report opens by itself; the button stays next to the error.
        self.assertTrue(spin_until(lambda: previews, 10000))
        self.assertTrue(previews[-1]["report"]["errors"])
        self.assertTrue(spin_until(lambda: composer.canSend, 10000))
        self.assertTrue(self.js(found))
        self.js(WINDOW_FIND + "inWindow(contentItem, 'leaksReviewButton').clicked()")
        self.assertTrue(spin_until(lambda: len(previews) == 2, 10000))
        self.assertTrue(self.shell.app_state.panelOpen)
        self.assertTrue(spin_until(lambda: not self.js(found)))


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestComposerQml(FakeProviderService):
    """Main.qml with a real service: the composer, its dialogs and the
    popovers load and update without QML warnings."""

    def test_qml_loads_and_dialogs_open_without_warnings(self):
        gui_app()
        from PySide6.QtCore import qInstallMessageHandler

        from codeveil.desktop.app import DesktopShell

        folder = tempfile.mkdtemp(dir=self.base)
        with open(os.path.join(folder, "A.kt"), "w", encoding="utf-8") as handle:
            handle.write(LINES)
        messages = []
        previous = qInstallMessageHandler(lambda mode, context, text: messages.append(text))
        try:
            for language in ("en", "es"):
                shell = DesktopShell(language, service=self.service)
                self.assertTrue(shell.load(), shell.warnings)
                composer = shell.bridges["composer"]
                self.assertTrue(spin_until(lambda: composer.ready))
                composer.attachFolder(QUrl.fromLocalFile(folder))
                self.assertTrue(spin_until(lambda: composer.selection.count == 1))
                spin_until(lambda: False, 300)
                composer.addSelection()
                composer.text = "hello"
                root = shell.window
                from PySide6.QtCore import QObject

                composer_item = None
                for child in root.findChildren(QObject):
                    if child.metaObject().indexOfMethod("openSnippet(QVariant)") >= 0:
                        composer_item = child
                        break
                self.assertIsNotNone(composer_item)
                composer_item.openSnippet(0)
                spin_until(lambda: False, 300)
                composer_item.openSnippet(-1)
                spin_until(lambda: False, 200)
                shell.app_state.setTheme("dark")
                spin_until(lambda: False, 200)
                shell.close()
                self.assertEqual(shell.warnings, [], language)
        finally:
            qInstallMessageHandler(previous)
        messages = [m for m in messages if not m.startswith("QFontDatabase")]
        self.assertEqual(messages, [])

    def test_snippet_dialog_variant_glow_and_large_view_without_warnings(self):
        gui_app()
        from PySide6.QtCore import QObject, qInstallMessageHandler

        from codeveil.desktop.app import DesktopShell

        messages = []
        previous = qInstallMessageHandler(lambda mode, context, text: messages.append(text))
        try:
            shell = DesktopShell("en", service=self.service)
            self.assertTrue(shell.load(), shell.warnings)
            composer = shell.bridges["composer"]
            self.assertTrue(spin_until(lambda: composer.ready))
            composer.saveSnippet(-1, "main", "xml", "android", True, ANDROID_XML, "", "")
            composer.saveSnippet(-1, "Big", "kotlin", "", True, "x\n" * 3000, "", "")
            spin_until(lambda: False, 200)
            root = shell.window  # keep the root wrapper alive while walking its children
            composer_item, glows = None, []
            for child in root.findChildren(QObject):
                meta = child.metaObject()
                if meta.indexOfMethod("openSnippet(QVariant)") >= 0:
                    composer_item = child
                if meta.className().startswith("AiGlow"):
                    glows.append(child)
            self.assertIsNotNone(composer_item)
            self.assertEqual(len(glows), 1)
            composer_item.openSnippet(0)
            spin_until(lambda: False, 200)
            glows[0].play()
            spin_until(lambda: False, 400)
            composer_item.openSnippet(1)
            spin_until(lambda: False, 300)
            shell.close()
            self.assertEqual(shell.warnings, [])
        finally:
            qInstallMessageHandler(previous)
        messages = [m for m in messages if not m.startswith("QFontDatabase")]
        self.assertEqual(messages, [])

    def test_include_checkbox_toggles_its_row_with_a_click(self):
        """A click on a row's Include box toggles that file, a large one
        too (the box once had no width and took no clicks)."""
        gui_app()
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtTest import QTest

        from codeveil.desktop.app import DesktopShell

        folder = tempfile.mkdtemp(dir=self.base)
        for name, text in (("Big.kt", BIG), ("Small.kt", "class S\n")):
            with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
                handle.write(text)
        shell = DesktopShell("en", service=self.service)
        self.assertTrue(shell.load(), shell.warnings)
        window = shell.window
        window.show()
        composer = shell.bridges["composer"]
        self.assertTrue(spin_until(lambda: composer.ready))
        composer.attachFolder(QUrl.fromLocalFile(folder))
        self.assertTrue(spin_until(lambda: composer.selection.count == 2))

        def boxes():
            root = window.contentItem()
            while root.parentItem() is not None:
                root = root.parentItem()
            found, stack = [], [root]
            while stack:
                item = stack.pop()
                if item.objectName() == "attachInclude" and item.isVisible():
                    found.append(item)
                stack.extend(item.childItems())
            return sorted(found, key=lambda box: box.mapToScene(QPointF(0, 0)).y())

        self.assertTrue(spin_until(lambda: len(boxes()) == 2))
        spin_until(lambda: False, 300)  # the popup's enter transition

        def click(row):
            box = boxes()[row]
            self.assertGreater(box.width(), 0)
            center = box.mapToScene(QPointF(box.width() / 2, box.height() / 2))
            QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                             QPoint(round(center.x()), round(center.y())))
            spin_until(lambda: False, 50)

        try:
            self.assertEqual(checked_rows(composer), [False, True])  # Big.kt first
            click(0)
            self.assertEqual(checked_rows(composer), [True, True])
            self.assertTrue(boxes()[0].property("checked"))
            self.assertEqual(composer.selectionStatus["params"]["checked"], 2)
            click(0)
            self.assertEqual(checked_rows(composer), [False, True])
            self.assertFalse(boxes()[0].property("checked"))
            click(1)
            self.assertEqual(checked_rows(composer), [False, False])
            self.assertEqual(composer.selectionStatus["params"]["checked"], 0)
            # The box follows the model after a toggle ("Check all").
            composer.checkAll(True)
            spin_until(lambda: False, 50)
            self.assertEqual([box.property("checked") for box in boxes()], [False, True])
        finally:
            shell.close()
        self.assertEqual(shell.warnings, [])


    def test_name_suggestions_open_while_typing_and_tab_inserts(self):
        gui_app()
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        from codeveil.desktop.app import DesktopShell

        shell = DesktopShell("en", service=self.service)
        self.assertTrue(shell.load(), shell.warnings)
        window = shell.window
        window.show()
        composer = shell.bridges["composer"]
        self.assertTrue(spin_until(lambda: composer.ready))
        code = "class ServiceDeskAPI {\n    fun retrieveDeskInfo(id: String): String = id\n}\n"
        composer.saveSnippet(-1, "ServiceDeskAPI", "kotlin", "", True, code, "", "")

        def find(predicate):
            root = window.contentItem()
            while root.parentItem() is not None:
                root = root.parentItem()
            stack = [root]
            while stack:
                item = stack.pop()
                if predicate(item):
                    return item
                stack.extend(item.childItems())
            return None

        field = find(lambda item: item.objectName() == "messageField")

        def type_text(text):
            from PySide6.QtCore import QCoreApplication, QEvent
            from PySide6.QtGui import QKeyEvent

            for char in text:
                key = Qt.Key.Key_Space if char == " " else Qt.Key(ord(char.upper()))
                for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                    QCoreApplication.sendEvent(
                        window, QKeyEvent(kind, key, Qt.KeyboardModifier.NoModifier, char))
            spin_until(lambda: False, 30)
        try:
            self.assertIsNotNone(field)
            field.forceActiveFocus()
            window.requestActivate()
            spin_until(lambda: field.hasActiveFocus(), 1000)
            type_text("fix retrieve desk")
            self.assertTrue(spin_until(lambda: composer.text == "fix retrieve desk"))
            spin_until(lambda: False, 100)
            QTest.keyClick(window, Qt.Key.Key_Tab)
            self.assertTrue(spin_until(lambda: composer.text == "fix retrieveDeskInfo"),
                            composer.text)
            # Closed after inserting: Enter now sends nothing new into the text.
            type_text(" now")
            self.assertTrue(spin_until(lambda: composer.text == "fix retrieveDeskInfo now"))
        finally:
            shell.close()
        self.assertEqual(shell.warnings, [])

if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestPastedCodeQml(QmlCase, FakeProviderService):
    """Pasting code in the message shows the offer; accepting opens the
    snippet dialog prefilled, and saving it takes the code out."""

    def test_paste_offer_accept_and_save(self):
        from PySide6.QtCore import QMetaObject, QObject
        from PySide6.QtGui import QGuiApplication, QKeySequence
        from PySide6.QtTest import QTest
        from test_desktop_settings import spin

        self.open_window()
        composer = self.shell.bridges["composer"]
        self.assertTrue(spin_until(lambda: composer.ready))
        bar = WINDOW_FIND + "return inWindow(contentItem, 'codeOfferBar') !== null"
        self.assertFalse(self.js(bar))
        QGuiApplication.clipboard().setText("Why is this empty?\n" + PASTED)
        self.js(WINDOW_FIND + "inWindow(contentItem, 'messageField').forceActiveFocus()")
        spin(50)
        QTest.keySequence(self.window, QKeySequence.StandardKey.Paste)
        self.assertTrue(spin_until(lambda: composer.text.endswith(PASTED)))
        self.assertTrue(self.wait_for(bar))
        self.js(WINDOW_FIND + "inWindow(contentItem, 'codeOfferAccept').clicked()")
        dialog = self.window.findChild(QObject, "snippetDialog")
        self.assertTrue(spin_until(lambda: dialog.property("opened")))
        field = lambda name: self.window.findChild(QObject, name).property("text")  # noqa: E731
        self.assertEqual(field("snippetName"), "OrderService.kt")
        self.assertEqual(dialog.property("currentLanguage")["id"], "kotlin")
        self.assertEqual(field("snippetCode"), PASTED)
        QMetaObject.invokeMethod(dialog, "save")
        self.assertTrue(spin_until(lambda: composer.attachments.count == 1))
        self.assertEqual(composer.text, "Why is this empty?")
        self.assertTrue(spin_until(lambda: not self.js(bar)))
        self.assertQuiet()

