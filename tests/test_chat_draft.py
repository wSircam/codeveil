"""Draft new chat: it does not exist on disk until the first send.

The UI opens a draft chat; Review calls service.draft_preview and Send
service.draft_send. The service builds the chat in memory with the
terms of the request and saves it only if the send goes well.
"""

from __future__ import annotations

import os
import sys
import unittest

import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from raw_network import raw_network_values  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from service_base import FakeProviderService  # noqa: E402
from test_api import CODE, INPUT_DOC, REAL_NAMES  # noqa: E402

from codeveil.errors import ErrorCode  # noqa: E402

SWIFT = {"filename": "Shop.swift", "label": "", "code": "struct Shop { let owner: String }",
         "mode": "auto"}
XML = {"filename": "activity_shop.xml", "label": "", "mode": "auto",
       "code": ('<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"\n'
                '    android:id="@+id/shopPanel" android:layout_width="match_parent" />')}


class TestDraft(FakeProviderService):
    def test_review_creates_nothing(self):
        data = self.call(self.service.draft_preview, dict(INPUT_DOC, terms=["Acme"]))
        self.assertTrue(data["ok"], data)
        self.assertIn("File: Cls1.kt", data["markdown"])
        for name in REAL_NAMES:
            self.assertNotIn(name, data["markdown"])
        self.assertEqual(self.chats_on_disk(), [])
        self.assertEqual(self.call(self.service.list_chats), [])
        self.assertEqual(self.fake.received, [])

    def test_send_creates_the_chat(self):
        data = self.call(self.service.draft_send, dict(INPUT_DOC))
        self.assertTrue(data["ok"], data)
        chat_id = data["chat_id"]
        self.assertEqual(self.chats_on_disk(), [chat_id + ".json"])
        chat = self.call(self.service.load_chat, chat_id)
        self.assertEqual(chat["status"], "active")
        self.assertNotIn("profile", chat)
        self.assertEqual([t["role"] for t in chat["turns"]], ["message", "response"])
        self.assertEqual(chat["goal"], "")
        # A second send goes to the created chat, not to another draft.
        self.call(self.service.send, chat_id, dict(INPUT_DOC))
        self.assertEqual(len(self.chats_on_disk()), 1)

    def test_mixed_chat_swift_kotlin_xml_sends(self):
        # A chat has no profile: any supported file type goes in one chat.
        fragments = [SWIFT, dict(INPUT_DOC["fragments"][0]), XML]
        data = self.call(self.service.draft_send, dict(
            INPUT_DOC, message="review Shop and the layout", fragments=fragments))
        self.assertTrue(data["ok"], data)
        sent = "\n".join(str(item) for item in self.fake.received)
        for name in REAL_NAMES + ("Shop", "owner", "shopPanel"):
            self.assertNotIn(name, sent)
        # The XML block is detected as Android XML: its attribute names stay plain.
        self.assertIn("android:layout_width", sent)
        chat = self.call(self.service.load_chat, data["chat_id"])
        self.assertNotIn("profile", chat)
        self.assertEqual(sorted(block["filename_real"] for block in chat["blocks"]),
                         ["PetRepository.kt", "Shop.swift", "activity_shop.xml"])
        # A second mixed send goes to the same chat.
        again = self.call(self.service.send, data["chat_id"], dict(
            INPUT_DOC, message="and now Shop again", fragments=[SWIFT, XML]))
        self.assertTrue(again["ok"], again)

    def test_stray_profile_in_the_body_is_ignored(self):
        data = self.call(self.service.draft_send, dict(INPUT_DOC, profile="cobol"))
        self.assertTrue(data["ok"], data)

    def test_failed_send_creates_nothing(self):
        self.fake.mode = "500"
        data = self.call(self.service.draft_send, dict(INPUT_DOC))
        self.assertFalse(data["ok"])
        self.assertEqual(data["error"]["code"], ErrorCode.PROVIDER_ERROR)
        self.assertEqual(data["error"]["status"], 500)
        self.assertIsNone(data["chat_id"])
        self.assertEqual(self.chats_on_disk(), [])

    @raw_network_values

    def test_leaks_without_force_create_nothing(self):
        data = self.call(self.service.draft_send, dict(
            INPUT_DOC, message="use the server 192.168.10.20"))
        self.assertFalse(data["ok"])
        self.assertTrue(data["report"]["errors"])
        self.assertEqual(self.chats_on_disk(), [])
        self.assertEqual(self.fake.received, [])

    def test_empty_creates_nothing(self):
        data = self.call(self.service.draft_send, {"message": "", "fragments": []}, expected=400)
        self.assertEqual(data["error"]["code"], ErrorCode.EMPTY_SEND)
        self.assertIn("empty send", data["error"]["message"])
        self.assertEqual(self.chats_on_disk(), [])

    def test_draft_terms(self):
        data = self.call(self.service.draft_send, dict(
            INPUT_DOC, message="request from Acme", terms=["Acme"]))
        self.assertTrue(data["ok"], data)
        self.assertNotIn("Acme", self.fake.received[0]["raw"])
        self.assertEqual(self.call(self.service.load_chat, data["chat_id"])["terms"], ["Acme"])

    def test_other_draft_actions_do_not_exist(self):
        # "new" is not a chat id: only preview and send exist for a draft.
        for call in (lambda: self.service.edit_chat("new", {}),
                     lambda: self.service.archive("new")):
            result = self.call(call, expected=400)
            self.assertEqual(result["error"]["code"], ErrorCode.INVALID_CHAT_ID)
        self.assertEqual(self.chats_on_disk(), [])

    def test_code_does_not_leave_unobfuscated(self):
        self.call(self.service.draft_send, dict(INPUT_DOC))
        for received in self.fake.received:
            for name in REAL_NAMES:
                self.assertNotIn(name, received["raw"])
            self.assertNotIn(CODE.split("\n")[0], received["raw"])


if __name__ == "__main__":
    unittest.main()
