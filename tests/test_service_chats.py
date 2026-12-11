"""Chat operations of the service as the UI calls them: the send
walk-through with the fake provider, chat lifecycle, ids, the
configuration view and the preview (detected terms, no side effects,
archived chats).
"""

from __future__ import annotations

import json
import os
import sys
import threading
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from service_base import (  # noqa: E402
    GOLDEN_FRAGMENTS,
    GOLDEN_INPUT_DOC,
    GOLDEN_REAL_NAMES,
    FakeProviderService,
    ServiceHome,
)
from test_api import KEY, REAL_NAMES, INPUT_DOC  # noqa: E402

from codeveil.errors import ErrorCode  # noqa: E402


class TestSendWalkthrough(FakeProviderService):
    def test_walkthrough(self):
        chat = self.call(self.service.create_chat,
                         {"title": "t", "goal": "improve findPets", "terms": []})
        preview = self.call(self.service.preview, chat["id"], INPUT_DOC)
        self.assertTrue(preview["ok"], preview)
        sent = self.call(self.service.send, chat["id"], INPUT_DOC)
        self.assertTrue(sent["ok"], sent)
        body = self.fake.received[0]["body"]
        self.assertEqual(body["messages"][1:], preview["messages"])
        for name in REAL_NAMES:
            self.assertNotIn(name, self.fake.received[0]["raw"])

        view = self.call(self.service.load_chat, chat["id"])
        code = [s for s in view["turns"][1]["segments"] if s["type"] == "code"][0]
        self.assertIn("findPets", code["code"])
        self.assertIn("NEW_age", view["new_pending"])

        configuration = self.call(self.service.config_json)
        self.assertNotIn("baseURL", json.dumps(configuration))
        self.assertNotIn(KEY, self.responses)
        self.assertNotIn(KEY, self.output)
        with open(self.chat_file(chat["id"]), encoding="utf-8") as handle:
            self.assertNotIn(KEY, handle.read())

    def test_provider_error_is_returned_verbatim(self):
        self.fake.mode = "401"
        chat = self.call(self.service.create_chat, {"title": "t", "goal": "g", "terms": []})
        result = self.call(self.service.send, chat["id"], INPUT_DOC)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], {
            "code": ErrorCode.PROVIDER_ERROR,
            "status": 401,
            "message": json.dumps({"error": {"message": "invalid key " + KEY}}),
        })



LAYOUT = (
    '<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"\n'
    '    android:layout_width="match_parent" />'
)


class TestVariants(FakeProviderService):
    """The variant of each block: "auto" resolved on accept, stored, and
    replaced by a new version; an undeclared one is rejected."""

    def body(self, variant=None, code=LAYOUT):
        fragment = {"filename": "activity_main.xml", "code": code, "mode": "auto"}
        if variant is not None:
            fragment["variant"] = variant
        return {"message": "review", "fragments": [fragment]}

    def test_auto_is_resolved_and_a_new_version_replaces_it(self):
        chat = self.create_chat()
        sent = self.call(self.service.send, chat["id"], self.body())
        self.assertTrue(sent["ok"], sent)
        self.assertEqual(self.read_chat(chat["id"])["blocks"][0]["variant"], "android")
        sent = self.call(self.service.send, chat["id"], self.body(""))
        self.assertTrue(sent["ok"], sent)
        blocks = self.read_chat(chat["id"])["blocks"]
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["variant"], "")

    def test_unknown_variant_is_rejected(self):
        chat = self.create_chat()
        for variant in ("maven", "AUTO"):
            with self.subTest(variant=variant):
                result = self.call(self.service.preview, chat["id"], self.body(variant),
                                   expected=400)
                self.assertEqual(result["error"]["code"], ErrorCode.UNSUPPORTED_VARIANT)
                self.assertEqual(result["error"]["params"],
                                 {"filename": "activity_main.xml", "variant": variant})

    def test_no_extension_is_rejected(self):
        chat = self.create_chat()
        body = {"message": "review", "fragments": [
            {"filename": "Payment", "code": "class Payment", "mode": "auto"}]}
        result = self.call(self.service.preview, chat["id"], body, expected=400)
        self.assertEqual(result["error"]["code"], ErrorCode.UNSUPPORTED_EXTENSION)


class TestChatLifecycle(ServiceHome):
    """Edit, preview without effects, listing and deletion."""

    def test_edit_chat(self):
        chat_id = self.create_chat()["id"]
        view = self.call(self.service.edit_chat, chat_id,
                         {"title": "new title", "goal": "new goal"})
        self.assertEqual(view["title"], "new title")
        stored = self.read_chat(chat_id)
        self.assertEqual(stored["title"], "new title")
        self.assertEqual(stored["goal"], "new goal")

    def _age(self, chat_id, updated="2020-01-01T00:00:00"):
        chat = self.service.store.load(chat_id)
        chat.updated = updated
        self.service.store.save(chat, touch=False)
        return updated

    def test_edit_chat_without_changes_keeps_the_date(self):
        chat_id = self.create_chat(title="Mine", goal="g")["id"]
        old = self._age(chat_id)
        view = self.call(self.service.edit_chat, chat_id, {"title": "Mine", "goal": "g"})
        self.assertEqual(view["title"], "Mine")
        self.assertEqual(self.read_chat(chat_id)["updated"], old)
        # Surrounding spaces do not count as a change either.
        self.call(self.service.edit_chat, chat_id, {"title": "  Mine ", "goal": "g"})
        self.assertEqual(self.read_chat(chat_id)["updated"], old)

    def test_edit_chat_with_an_empty_title_keeps_the_title(self):
        chat_id = self.create_chat(title="Mine", goal="g")["id"]
        old = self._age(chat_id)
        view = self.call(self.service.edit_chat, chat_id, {"title": "  ", "goal": "g"})
        self.assertEqual(view["title"], "Mine")
        stored = self.read_chat(chat_id)
        self.assertEqual((stored["title"], stored["updated"]), ("Mine", old))
        # Only the goal changes: the title stays.
        self.call(self.service.edit_chat, chat_id, {"title": "", "goal": "other"})
        stored = self.read_chat(chat_id)
        self.assertEqual((stored["title"], stored["goal"]), ("Mine", "other"))

    def test_preview_twice_and_listing(self):
        chat_id = self.create_chat()["id"]
        snapshot = self.read_chat(chat_id)
        preview = self.call(self.service.preview, chat_id, GOLDEN_INPUT_DOC)
        self.assertTrue(preview["ok"], preview)
        again = self.call(self.service.preview, chat_id, GOLDEN_INPUT_DOC)
        self.assertEqual(preview["markdown"], again["markdown"])
        self.assertEqual(self.read_chat(chat_id), snapshot)
        for name in GOLDEN_REAL_NAMES:
            self.assertNotIn(name, preview["markdown"])

        # The list does not contain code names.
        listing = self.call(self.service.list_chats)
        self.assertTrue(any(item["id"] == chat_id for item in listing))
        self.assertNotIn("BookRepository", json.dumps(listing))

        # Nothing with real names is printed.
        for name in GOLDEN_REAL_NAMES:
            self.assertNotIn(name, self.output)

    def test_delete_removes_only_the_json(self):
        chat_id = self.create_chat()["id"]
        self.assertEqual(self.call(self.service.delete_chat, chat_id), {"ok": True})
        self.assertFalse(os.path.exists(self.chat_file(chat_id)))
        self.assertEqual(sorted(os.listdir(self.base)), ["ai", "home"])


class TestIdsAndViews(ServiceHome):
    """Chat ids, unknown chats and what the configuration view exposes."""

    def test_invalid_id(self):
        self.create_chat()
        for chat_id in ("invalid", "../x", "new"):
            result = self.call(self.service.send, chat_id, {}, expected=400)
            self.assertEqual(result["error"]["code"], ErrorCode.INVALID_CHAT_ID, chat_id)
            self.assertTrue(result["error"]["message"])

    def test_unknown_chat(self):
        result = self.call(self.service.load_chat, "20200101-000000-abcd", expected=400)
        self.assertEqual(result["error"]["code"], ErrorCode.CHAT_NOT_FOUND)

    def test_config_and_view(self):
        chat = self.create_chat()
        data = self.call(self.service.config_json)
        for key in ("workspace_root", "default_mode", "cli_instructions_filename"):
            self.assertNotIn(key, data)
        for key in ("terms_txt", "user_txt", "languages",
                    "providers", "default_model", "teams"):
            self.assertIn(key, data)
        view = self.call(self.service.load_chat, chat["id"])
        for key in ("mode", "workspace_path", "starter_message", "profile"):
            self.assertNotIn(key, view)

    def test_mode_in_the_request_is_ignored(self):
        chat = self.call(self.service.create_chat, {"title": "t", "mode": "folder"})
        self.assertNotIn("mode", self.read_chat(chat["id"]))


class TestPreview(ServiceHome):
    """Preview: detected terms, no side effects, sending without providers
    and archived chats."""

    def test_sensitive_term_survives(self):
        chat = self.create_chat(terms=["bankxyz"])
        input_doc = {
            "message": "check the gateway and notify at https://example.com/flow",
            "fragments": GOLDEN_FRAGMENTS,
            "provider": None,
            "model": None,
        }
        preview = self.call(self.service.preview, chat["id"], input_doc)
        # The URL travels as a marker, so it no longer blocks the preview.
        self.assertTrue(preview["ok"], preview)
        self.assertFalse(any("URL" in e for e in preview["report"]["errors"]))
        self.assertNotIn("example.com", json.dumps(preview["messages"]))
        self.assertIn("URL_1", json.dumps(preview["messages"]))

    def test_preview_without_effects(self):
        chat = self.create_chat()
        snapshot = self.read_chat(chat["id"])
        preview = self.call(self.service.preview, chat["id"], GOLDEN_INPUT_DOC)
        self.assertTrue(preview["ok"], preview)
        self.assertEqual([m["role"] for m in preview["messages"]], ["user"])
        self.assertIn("File: Cls1.kt", preview["markdown"])
        for name in GOLDEN_REAL_NAMES:
            self.assertNotIn(name, preview["markdown"])
        self.assertEqual(self.read_chat(chat["id"]), snapshot)

    def test_send_without_providers(self):
        chat = self.create_chat()
        data = self.call(self.service.send, chat["id"], GOLDEN_INPUT_DOC)
        self.assertFalse(data["ok"])
        self.assertEqual(data["error"]["code"], ErrorCode.NO_PROVIDERS)
        self.assertIn("no providers configured", data["error"]["message"])
        self.assertEqual(self.read_chat(chat["id"])["turns"], [])

    def test_archived_chat_rejects_preview(self):
        chat = self.create_chat()
        self.assertEqual(self.call(self.service.archive, chat["id"])["status"], "archived")
        result = self.call(self.service.preview, chat["id"],
                           {"message": "hello", "fragments": []}, expected=400)
        self.assertEqual(result["error"]["code"], ErrorCode.CHAT_ARCHIVED)


class TestForcedSend(FakeProviderService):
    """force only covers the leak findings the user reviewed."""

    def setUp(self):
        super().setUp()
        # The guard is tested with network values as the leak (raw_network.py).
        patcher = mock.patch("codeveil.core.textproc._apply_network", lambda text, mapping: text)
        patcher.start()
        self.addCleanup(patcher.stop)

    LEAKY = "mail a@b.com from 10.0.0.1"

    def body(self, **extra):
        return dict({"message": self.LEAKY, "fragments": []}, **extra)

    def reviewed(self, chat_id, message=None):
        body = self.body() if message is None else self.body(message=message)
        preview = self.call(self.service.preview, chat_id, body)
        self.assertGreaterEqual(len(preview["report"]["errors"]), 2, preview)
        self.assertGreaterEqual(len(preview["findings"]), 2, preview)
        return preview["report"]["errors"], preview["findings"]

    def test_force_with_the_reviewed_findings_sends(self):
        chat = self.create_chat()
        errors, findings = self.reviewed(chat["id"])
        sent = self.call(self.service.send, chat["id"],
                         self.body(force=True, reviewed_errors=errors,
                                   reviewed_findings=findings))
        self.assertTrue(sent["ok"], sent)
        self.assertEqual(len(self.fake.received), 1)

    def test_findings_are_opaque_and_per_value(self):
        chat = self.create_chat()
        _, findings = self.reviewed(chat["id"])
        _, other = self.reviewed(chat["id"], "mail c@d.com from 10.0.0.1")
        for item in findings + other:
            self.assertRegex(item, r"^[a-z]+:[0-9a-f]{24}$")
        self.assertNotIn("a@b.com", json.dumps(findings))
        # Same IP, another email (and its host): the IP finding is shared,
        # the email ones differ.
        shared = set(findings) & set(other)
        self.assertEqual([item.split(":")[0] for item in shared], ["ip"])
        self.assertNotEqual(set(findings), set(other))

    def test_a_new_leak_of_a_reviewed_kind_is_not_covered(self):
        chat = self.create_chat()
        errors, findings = self.reviewed(chat["id"])
        # The turn now carries another email: same error list, new finding.
        body = self.body(message="mail c@d.com from 10.0.0.1", force=True,
                         reviewed_errors=errors, reviewed_findings=findings)
        sent = self.call(self.service.send, chat["id"], body)
        self.assertFalse(sent["ok"])
        self.assertEqual(sent["error"]["code"], ErrorCode.LEAKS_DETECTED)
        self.assertEqual(self.fake.received, [])

    def test_force_without_reviewed_findings_covers_no_finding(self):
        chat = self.create_chat()
        errors, _ = self.reviewed(chat["id"])
        sent = self.call(self.service.send, chat["id"],
                         self.body(force=True, reviewed_errors=errors))
        self.assertFalse(sent["ok"])
        self.assertEqual(sent["error"]["code"], ErrorCode.LEAKS_DETECTED)
        self.assertEqual(self.fake.received, [])

    def test_force_with_unreviewed_findings_is_a_leak_rejection(self):
        chat = self.create_chat()
        errors, findings = self.reviewed(chat["id"])
        for reviewed in (errors[:1], [], None):
            body = self.body(force=True, reviewed_findings=findings)
            if reviewed is not None:
                body["reviewed_errors"] = reviewed
            sent = self.call(self.service.send, chat["id"], body)
            self.assertFalse(sent["ok"])
            self.assertEqual(sent["error"]["code"], ErrorCode.LEAKS_DETECTED)
        self.assertEqual(self.fake.received, [])

    def test_draft_send_is_guarded_too(self):
        sent = self.call(self.service.draft_send,
                         self.body(force=True, reviewed_errors=["leak: URL in the output"]))
        self.assertFalse(sent["ok"])
        self.assertEqual(self.fake.received, [])
        self.assertEqual(self.chats_on_disk(), [])


class TestChatBusy(FakeProviderService):
    """Short chat actions do not wait behind a send: CHAT_BUSY (409)."""

    def test_short_actions_fail_fast_while_the_chat_is_locked(self):
        chat = self.create_chat()
        chat_id = chat["id"]
        self.service.busy_timeout = 0.05
        lock = self.service.lock(chat_id)
        lock.acquire()
        try:
            calls = [
                (self.service.set_reasoning, chat_id, {"reasoning_effort": "high"}),
                (self.service.edit_chat, chat_id, {"title": "x", "goal": ""}),
                (self.service.resolve_new, chat_id, {"name": "NEW_X"}),
                (self.service.archive, chat_id),
                (self.service.unarchive, chat_id),
                (self.service.delete_chat, chat_id),
            ]
            for fn, *args in calls:
                result = self.call(fn, *args, expected=409)
                self.assertEqual(result["error"]["code"], ErrorCode.CHAT_BUSY, fn.__name__)
        finally:
            lock.release()
        self.assertEqual(self.read_chat(chat_id)["title"], "test")
        self.assertTrue(self.call(self.service.archive, chat_id)["ok"])
        self.assertTrue(self.call(self.service.unarchive, chat_id)["ok"])
        # A short holder (the automatic title saving) is waited for, and
        # the archive is not lost to its save.
        self.service.busy_timeout = 2.0
        lock.acquire()
        releaser = threading.Timer(0.1, lock.release)
        releaser.start()
        try:
            self.assertEqual(self.call(self.service.archive, chat_id)["status"], "archived")
        finally:
            releaser.join()
        self.assertEqual(self.read_chat(chat_id)["status"], "archived")
        self.assertTrue(self.call(self.service.delete_chat, chat_id)["ok"])
        self.assertEqual(self.chats_on_disk(), [])


UNTAGGED_RESPONSE = (
    "Try this:\n\n"
    "```\n"
    "class Cls1(private val prop1: Cls2) {\n"
    "    fun fn1(prop2: String): List<Cls3> = prop1.fn2(prop2)\n"
    "}\n"
    "```\n"
)


class TestBlockLanguage(FakeProviderService):
    """set_block_language: stored per block, applied on every view, the
    block restored again from the stored text; invalid input rejected."""

    def send_untagged(self):
        self.fake.response = lambda: (200, {"choices": [
            {"message": {"role": "assistant", "content": UNTAGGED_RESPONSE}}]})
        chat = self.create_chat()
        sent = self.call(self.service.send, chat["id"], INPUT_DOC)
        self.assertTrue(sent["ok"], sent)
        return chat["id"]

    def code_segment(self, chat_id):
        turn = self.call(self.service.load_chat, chat_id)["turns"][1]
        return turn["segments"][1]

    def test_choice_is_stored_and_restores_again(self):
        chat_id = self.send_untagged()
        segment = self.code_segment(chat_id)
        self.assertEqual((segment["language"], segment["source"]), ("kotlin", "single"))
        self.assertIn("PetRepository", segment["code"])
        updated = self.read_chat(chat_id)["updated"]

        result = self.call(self.service.set_block_language, chat_id, 2, 1, "", "")
        self.assertTrue(result["ok"])
        self.assertEqual((result["segment"]["language"], result["segment"]["source"]),
                         ("", "user"))
        self.assertIn("PetRepository", result["segment"]["code"])
        self.assertIsInstance(result["warnings"], list)
        stored = self.read_chat(chat_id)
        self.assertEqual(stored["turns"][1]["meta"]["block_languages"],
                         {"1": {"language": "", "variant": ""}})
        self.assertEqual(stored["turns"][1]["text"], UNTAGGED_RESPONSE)
        self.assertEqual(stored["updated"], updated)
        self.assertEqual(self.code_segment(chat_id), result["segment"])

        result = self.call(self.service.set_block_language, chat_id, 2, 1, "xml", "android")
        self.assertEqual((result["segment"]["language"], result["segment"]["variant"],
                          result["segment"]["source"], result["segment"]["variant_auto"]),
                         ("xml", "android", "user", False))
        self.assertEqual(self.code_segment(chat_id)["language"], "xml")

    def test_invalid_choices_are_rejected(self):
        chat_id = self.send_untagged()
        for turn, index, language, variant in (
            (2, 1, "cobol", ""), (2, 1, "kotlin", "android"), (2, 1, "", "android"),
            (2, 1, "xml", "auto"), (2, 1, None, ""), (2, 0, "kotlin", ""),
            (2, 5, "kotlin", ""), (1, 1, "kotlin", ""), (9, 1, "kotlin", ""),
            (2, "1", "kotlin", ""),
        ):
            with self.subTest(turn=turn, index=index, language=language, variant=variant):
                result = self.call(self.service.set_block_language, chat_id, turn, index,
                                   language, variant, expected=400)
                self.assertEqual(result["error"]["code"], ErrorCode.INVALID_BLOCK_LANGUAGE)
        self.assertNotIn("block_languages", self.read_chat(chat_id)["turns"][1]["meta"])

    def test_archived_chat_is_read_only(self):
        chat_id = self.send_untagged()
        self.call(self.service.archive, chat_id)
        result = self.call(self.service.set_block_language, chat_id, 2, 1, "", "",
                           expected=400)
        self.assertEqual(result["error"]["code"], ErrorCode.CHAT_ARCHIVED)
