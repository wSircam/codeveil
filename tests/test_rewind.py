"""Edit a message (rewind) and fork a chat (chat/rewind.py, service)."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import INPUT_DOC, REAL_NAMES  # noqa: E402
from test_service import BaseService  # noqa: E402

from codeveil.chat.rewind import rewind  # noqa: E402
from codeveil.errors import ErrorCode  # noqa: E402


class TestRewind(BaseService):
    def two_sends(self):
        chat = self.chat()
        self.assertTrue(self.service.send(chat["id"], INPUT_DOC)["ok"])
        self.assertTrue(self.service.send(
            chat["id"], {"message": "And the tests?", "fragments": []})["ok"])
        return chat["id"]

    def test_message_source_gives_the_real_text_and_snippets(self):
        chat_id = self.two_sends()
        first = self.service.message_source(chat_id, 1)
        self.assertEqual(first["text"], INPUT_DOC["message"])
        self.assertEqual([f["filename"] for f in first["fragments"]], ["PetRepository.kt"])
        self.assertEqual(first["fragments"][0]["code"].strip(),
                         INPUT_DOC["fragments"][0]["code"].strip())
        second = self.service.message_source(chat_id, 3)
        self.assertEqual(second, {"text": "And the tests?", "fragments": []})
        self.assertAppError(ErrorCode.INVALID_TURN, 400, self.service.message_source, chat_id, 2)

    def test_edit_send_replaces_the_message_and_what_follows(self):
        chat_id = self.two_sends()
        result = self.service.send(chat_id, {"message": "Only the docs.", "fragments": [],
                                             "edit_from": 3})
        self.assertTrue(result["ok"], result)
        view = self.service.load_chat(chat_id)
        self.assertEqual([(t["n"], t["role"]) for t in view["turns"]],
                         [(1, "message"), (2, "response"), (3, "message"), (4, "response")])
        self.assertEqual(view["turns"][2]["text"], "Only the docs.")
        # The history sent is the one before the edited message.
        sent = self.fake.received[-1]["body"]["messages"]
        self.assertNotIn("And the tests?", str(sent))
        self.assertEqual(len([m for m in sent if m["role"] == "user"]), 2)

    def test_editing_the_first_message_drops_its_blocks(self):
        chat_id = self.two_sends()
        self.assertTrue(self.service.send(chat_id, {"message": "Start over.", "fragments": [],
                                                    "edit_from": 1})["ok"])
        view = self.service.load_chat(chat_id)
        self.assertEqual(len(view["turns"]), 2)
        self.assertEqual(view["blocks"], [])
        for real in REAL_NAMES:
            self.assertNotIn(real, self.fake.received[-1]["raw"])

    def test_a_failed_edit_send_leaves_the_chat_as_it_was(self):
        chat_id = self.two_sends()
        before = self.service.load_chat(chat_id)
        self.fake.mode = "500"
        result = self.service.send(chat_id, {"message": "x", "fragments": [], "edit_from": 3})
        self.assertFalse(result["ok"])
        self.assertEqual(self.service.load_chat(chat_id)["turns"], before["turns"])

    def test_fork_starts_a_new_chat_with_the_earlier_history(self):
        chat_id = self.two_sends()
        result = self.service.draft_send({"message": "Another way.", "fragments": [],
                                          "fork": {"chat_id": chat_id, "before": 3}})
        self.assertTrue(result["ok"], result)
        fork = self.service.load_chat(result["chat_id"])
        self.assertNotEqual(fork["id"], chat_id)
        self.assertEqual([t["role"] for t in fork["turns"]],
                         ["message", "response", "message", "response"])
        self.assertEqual(fork["turns"][2]["text"], "Another way.")
        self.assertEqual(fork["goal"], "improve findPets")
        self.assertEqual(len(fork["blocks"]), 1)
        # The source is untouched.
        self.assertEqual(len(self.service.load_chat(chat_id)["turns"]), 4)

    def test_fork_preview_and_bad_turns(self):
        chat_id = self.two_sends()
        preview = self.service.draft_preview({"message": "Another way.", "fragments": [],
                                              "fork": {"chat_id": chat_id, "before": 3}})
        self.assertEqual(len([m for m in preview["messages"] if m["role"] == "user"]), 2)
        for before in (2, 9, 0, "3", True):
            self.assertAppError(ErrorCode.INVALID_TURN, 400, self.service.draft_preview,
                                {"message": "x", "fork": {"chat_id": chat_id, "before": before}})
        self.assertAppError(ErrorCode.INVALID_TURN, 400, self.service.preview, chat_id,
                            {"message": "x", "edit_from": 2})


class TestDiscardedTokens(BaseService):
    def test_rewind_adds_the_dropped_calls_to_discarded_tokens(self):
        chat = self.chat()
        self.assertTrue(self.service.send(chat["id"], INPUT_DOC)["ok"])
        self.assertTrue(self.service.send(chat["id"], {"message": "more", "fragments": []})["ok"])
        stored = self.service.store.load(chat["id"])
        stored.turns[3].meta["tokens"] = {"input": 100, "output": 20}
        stored.discarded_tokens = {"input": 5, "output": 1}
        rewind(stored, 3)
        self.assertEqual(stored.discarded_tokens, {"input": 105, "output": 21})
        self.service.store.save(stored)
        view = self.service.load_chat(chat["id"])
        self.assertEqual(view["discarded_tokens"], {"input": 105, "output": 21})
        self.assertEqual(len(view["turns"]), 2)


if __name__ == "__main__":
    unittest.main()
