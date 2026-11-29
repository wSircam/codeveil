"""Chat operations of the service as the UI calls them: the send
walk-through with the fake provider, chat lifecycle, ids, the
configuration view and the preview (detected terms, no side effects,
archived chats).
"""

from __future__ import annotations

import json
import os
import sys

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
        for key in ("terms_txt", "user_txt", "languages", "profiles", "default_profile",
                    "providers", "default_model", "teams"):
            self.assertIn(key, data)
        view = self.call(self.service.load_chat, chat["id"])
        for key in ("mode", "workspace_path", "starter_message"):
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
        self.assertFalse(preview["ok"])
        self.assertTrue(any("URL" in e for e in preview["report"]["errors"]))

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
