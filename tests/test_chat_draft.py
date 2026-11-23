"""Draft new chat: it does not exist on disk until the first send.

The page opens a draft chat (id "new"); Review uses
POST /api/chats/new/preview and Send POST /api/chats/new/send.
The server builds the chat in memory with the profile and the terms of
the body and saves it only if the send goes well.
"""

from __future__ import annotations

import http.client
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import CODE, REAL_NAMES  # noqa: E402
from test_api_server import INPUT_DOC, BaseServerApi  # noqa: E402

from codeveil.errors import ErrorCode  # noqa: E402

SWIFT = {"filename": "Shop.swift", "label": "", "code": "struct Shop { let owner: String }",
         "mode": "auto"}


class TestDraft(BaseServerApi):
    def chats_on_disk(self):
        folder = os.path.join(self.home, "chats")
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

    def test_review_creates_nothing(self):
        data = self.post("/api/chats/new/preview", dict(INPUT_DOC, terms=["Acme"]))
        self.assertTrue(data["ok"], data)
        self.assertIn("File: Cls1.kt", data["markdown"])
        for name in REAL_NAMES:
            self.assertNotIn(name, data["markdown"])
        self.assertEqual(self.chats_on_disk(), [])
        self.assertEqual(self.get("/api/chats"), [])
        self.assertEqual(self.fake.received, [])

    def test_send_creates_the_chat_with_its_profile(self):
        data = self.post("/api/chats/new/send", dict(INPUT_DOC, profile="android"))
        self.assertTrue(data["ok"], data)
        chat_id = data["chat_id"]
        self.assertEqual(self.chats_on_disk(), [chat_id + ".json"])
        chat = self.get("/api/chats/" + chat_id)
        self.assertEqual((chat["profile"], chat["mode"], chat["status"]), ("android", "api", "active"))
        self.assertEqual([t["role"] for t in chat["turns"]], ["message", "response"])
        self.assertEqual(chat["goal"], "")
        # A second send goes to the created chat, not to another draft.
        self.post("/api/chats/%s/send" % chat_id, dict(INPUT_DOC))
        self.assertEqual(len(self.chats_on_disk()), 1)

    def test_ios_profile_and_extension_outside_the_profile(self):
        bad = self.post("/api/chats/new/send", dict(INPUT_DOC, profile="ios"), expected=400)
        self.assertEqual(bad["error"]["code"], ErrorCode.EXTENSION_NOT_IN_PROFILE)
        self.assertIn("this chat is iOS (Swift)", bad["error"]["message"])
        self.assertEqual(self.chats_on_disk(), [])
        data = self.post("/api/chats/new/send", dict(
            INPUT_DOC, profile="ios", message="review Shop", fragments=[SWIFT]))
        self.assertTrue(data["ok"], data)
        self.assertEqual(self.get("/api/chats/" + data["chat_id"])["profile"], "ios")

    def test_unknown_profile_creates_nothing(self):
        data = self.post("/api/chats/new/send", dict(INPUT_DOC, profile="cobol"), expected=400)
        self.assertEqual(data["error"]["code"], ErrorCode.INVALID_CHAT_PROFILE)
        self.assertEqual(self.chats_on_disk(), [])

    def test_failed_send_creates_nothing(self):
        self.fake.mode = "500"
        data = self.post("/api/chats/new/send", dict(INPUT_DOC))
        self.assertFalse(data["ok"])
        self.assertEqual(data["error"]["code"], ErrorCode.PROVIDER_ERROR)
        self.assertEqual(data["error"]["status"], 500)
        self.assertIsNone(data["chat_id"])
        self.assertEqual(self.chats_on_disk(), [])

    def test_leaks_without_force_create_nothing(self):
        data = self.post("/api/chats/new/send", dict(
            INPUT_DOC, message="use the server 192.168.10.20"))
        self.assertFalse(data["ok"])
        self.assertTrue(data["report"]["errors"])
        self.assertEqual(self.chats_on_disk(), [])
        self.assertEqual(self.fake.received, [])

    def test_empty_creates_nothing(self):
        data = self.post("/api/chats/new/send", {"message": "", "fragments": []},
                         expected=400)
        self.assertEqual(data["error"]["code"], ErrorCode.EMPTY_SEND)
        self.assertIn("empty send", data["error"]["message"])
        self.assertEqual(self.chats_on_disk(), [])

    def test_draft_terms(self):
        data = self.post("/api/chats/new/send", dict(
            INPUT_DOC, message="request from Acme", terms=["Acme"]))
        self.assertTrue(data["ok"], data)
        self.assertNotIn("Acme", self.fake.received[0]["raw"])
        self.assertEqual(self.get("/api/chats/" + data["chat_id"])["terms"], ["Acme"])

    def without_token(self, method, path):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=20)
        try:
            body = json.dumps(INPUT_DOC).encode("utf-8") if method == "POST" else None
            connection.request(method, path, body=body, headers={"Content-Type": "application/json"})
            return connection.getresponse().status
        finally:
            connection.close()

    def test_access_control(self):
        chat = self.post("/api/chats", {"mode": "api"})
        for method, path in (("POST", "/api/chats/new/send"),
                             ("POST", "/api/chats/new/preview"),
                             ("GET", "/api/chats/%s/title" % chat["id"])):
            self.assertEqual(self.without_token(method, path), 403, path)
        self.assertEqual(self.fake.received, [])

    def test_other_draft_actions_do_not_exist(self):
        for action in ("edit", "rebuild", "archive"):
            self.post("/api/chats/new/" + action, {}, expected=400)
        self.assertEqual(self.chats_on_disk(), [])

    def test_code_does_not_leave_unobfuscated(self):
        self.post("/api/chats/new/send", dict(INPUT_DOC))
        for received in self.fake.received:
            for name in REAL_NAMES:
                self.assertNotIn(name, received["raw"])
            self.assertNotIn(CODE.split("\n")[0], received["raw"])


if __name__ == "__main__":
    unittest.main()
