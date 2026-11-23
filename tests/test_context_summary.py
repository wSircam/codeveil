"""Tests of "Rebuild context" with a summary (rebuild with summary=True).

Local fake provider (the one from test_api) that distinguishes the
summary request (last message = instruction of templates/summary_api.md)
and answers a summary in aliases; the raw body it receives is checked.
"""

from __future__ import annotations

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import (  # noqa: E402
    CODE_BREED, REAL_NAMES_TURN_2, AI_RESPONSE, BaseApi, FakeProvider, config_for,
)
from test_api_server import BaseServerApi, INPUT_DOC  # noqa: E402

from codeveil import api  # noqa: E402
from codeveil.api import SUMMARY_TITLE, preview_turn_api, send_turn_api  # noqa: E402
from codeveil.errors import ErrorCode  # noqa: E402
from codeveil.folder_mode import Fragment  # noqa: E402
from codeveil.template import load_api_summary  # noqa: E402
from codeveil.views import chat_view, chat_tokens  # noqa: E402

AI_SUMMARY = (
    "## Goal\n"
    "Add an age filter in `fn1` of Cls1.\n\n"
    "## Pending\n"
    "- review fn2 in Cls1.kt\n"
)
RESPONSE_USAGE = {"prompt_tokens": 100, "completion_tokens": 20}
SUMMARY_USAGE = {"prompt_tokens": 300, "completion_tokens": 40}


class FakeWithSummary(FakeProvider):
    """Answers the summary to the summary request; summary_mode="500"
    makes it fail and main_mode="500" makes the rest fail."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.summary_mode = "ok"
        self.main_mode = "ok"

    def is_summary(self, request) -> bool:
        messages = request["body"]["messages"]
        return messages[-1]["content"].endswith(load_api_summary())

    def response(self):
        request = self.received[-1]
        if self.is_summary(request):
            if self.summary_mode == "500":
                return 500, {"error": "failure"}
            text, usage = AI_SUMMARY, SUMMARY_USAGE
        else:
            if self.main_mode == "500":
                return 500, {"error": "failure"}
            text, usage = AI_RESPONSE, RESPONSE_USAGE
        return 200, {"choices": [{"message": {"role": "assistant", "content": text}}],
                     "usage": usage}

    def summaries(self) -> int:
        return sum(1 for request in self.received if self.is_summary(request))


class BaseSummary(BaseApi):
    def setUp(self):
        super().setUp()
        api._PENDING_SUMMARIES.clear()
        self.addCleanup(api._PENDING_SUMMARIES.clear)
        self.fake = FakeWithSummary()
        self.addCleanup(self.fake.close)

    def send(self, fake, message="continue", fragments=None, rebuild=False, timeout=5,
             summary=False):
        if fragments is None:
            fragments = []
        return send_turn_api(
            self.chat, message, fragments, None, config_for(fake, timeout),
            self.home, rebuild=rebuild, store=self.store, summary=summary,
        )

    def two_turns(self):
        from test_api import CODE, MESSAGE
        self.assertTrue(self.send(self.fake, MESSAGE,
                                  [Fragment("PetRepository.kt", CODE)]).ok)
        self.assertTrue(self.send(self.fake, "another", [Fragment("Breed.kt", CODE_BREED)]).ok)


class TestSummary(BaseSummary):
    def test_summary_saved_and_resent(self):
        self.two_turns()
        previous = [dict(m) for m in self.fake.received[1]["body"]["messages"]]
        result = self.send(self.fake, "", [], rebuild=True, summary=True)
        self.assertTrue(result.ok, result.error)
        self.assertEqual(len(self.fake.received), 4)

        # First call: history as it would travel + summary instruction.
        request = self.fake.received[2]["body"]["messages"]
        self.assertEqual([m["role"] for m in request],
                         ["system", "user", "assistant", "user", "assistant", "user"])
        self.assertEqual(request[0], previous[0])
        self.assertEqual(request[1:4], previous[1:4])
        self.assertEqual(request[5]["content"], load_api_summary())

        # Second call: rebuild with the summary as it arrived.
        rebuild = self.fake.received[3]["body"]["messages"]
        self.assertEqual([m["role"] for m in rebuild], ["system", "user"])
        content = rebuild[1]["content"]
        self.assertIn(SUMMARY_TITLE + "\n" + AI_SUMMARY.strip(), content)
        self.assertTrue(content.startswith("Goal: improve fn1\n\n" + SUMMARY_TITLE))
        self.assertIn("File: Cls1.kt", content)
        self.assertIn("File: Cls4.kt", content)

        meta = self.chat.turns[-2].meta
        self.assertTrue(meta["rebuild"])
        self.assertEqual(meta["summary"], AI_SUMMARY.strip())
        saved = json.loads(self.chat_json())["turns"][-2]["meta"]
        self.assertEqual(saved["summary"], AI_SUMMARY.strip())

        # The next send rebuilds the same message (stable history).
        self.assertTrue(self.send(self.fake, "continue", []).ok)
        following = self.fake.received[4]["body"]["messages"]
        self.assertEqual([m["role"] for m in following], ["system", "user", "assistant", "user"])
        self.assertEqual(following[1]["content"], content)
        preview = preview_turn_api(self.chat, "and now?", [])
        self.assertEqual(preview.messages[0]["content"], content)

        # None of the real text travels in any call.
        for request in self.fake.received:
            self.assert_no_real(request["raw"], REAL_NAMES_TURN_2)

    def test_summary_failure_changes_nothing(self):
        self.two_turns()
        before = self.chat_json()
        turns = len(self.chat.turns)
        mapping = self.chat.mapping.to_dict() if hasattr(self.chat.mapping, "to_dict") else None
        self.fake.summary_mode = "500"
        result = self.send(self.fake, "message", [], rebuild=True, summary=True)
        self.assertFalse(result.ok)
        # A provider HTTP error is passed through unmodified.
        self.assertEqual(result.error["code"], ErrorCode.PROVIDER_ERROR)
        self.assertEqual(result.error["status"], 500)
        self.assertEqual(len(self.fake.received), 3)
        self.assertEqual(len(self.chat.turns), turns)
        self.assertEqual(self.chat_json(), before)
        if mapping is not None:
            self.assertEqual(self.chat.mapping.to_dict(), mapping)
        # Retrying (or unchecking the box) works.
        self.fake.summary_mode = "ok"
        self.assertTrue(self.send(self.fake, "message", [], rebuild=True, summary=True).ok)

    def test_non_provider_summary_failure_has_its_own_code(self):
        self.two_turns()
        self.fake.close()
        result = self.send(self.fake, "message", [], rebuild=True, summary=True)
        self.assertFalse(result.ok)
        self.assertEqual(result.error["code"], ErrorCode.SUMMARY_FAILED)
        self.assertEqual(result.error["params"]["reason_code"],
                         ErrorCode.PROVIDER_NETWORK_ERROR)

    def test_without_checkbox_same_as_today(self):
        self.two_turns()
        preview = preview_turn_api(self.chat, "", [], rebuild=True)
        result = self.send(self.fake, "", [], rebuild=True, summary=False)
        self.assertTrue(result.ok, result.error)
        self.assertEqual(len(self.fake.received), 3)
        self.assertEqual(self.fake.received[2]["body"]["messages"][1:], preview.messages)
        self.assertNotIn(SUMMARY_TITLE, self.fake.received[2]["raw"])
        meta = self.chat.turns[-2].meta
        self.assertNotIn("summary", meta)
        self.assertNotIn("tokens_summary", meta)
        view = chat_view(self.chat)["turns"][-2]
        self.assertNotIn("context_summary", view)
        self.assertIsNone(result.tokens_summary)

    def test_summed_tokens(self):
        self.two_turns()
        result = self.send(self.fake, "", [], rebuild=True, summary=True)
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.tokens, {"input": 100, "output": 20})
        self.assertEqual(result.tokens_summary, {"input": 300, "output": 40})
        self.assertEqual(self.chat.turns[-2].meta["tokens_summary"], {"input": 300, "output": 40})
        total = chat_tokens(self.chat)
        self.assertEqual(total, {"input": 3 * 100 + 300, "output": 3 * 20 + 40, "partial": False})
        view = chat_view(self.chat)
        self.assertEqual(view["tokens"], total)
        self.assertEqual(view["turns"][-2]["tokens_summary"], {"input": 300, "output": 40})

    def test_summary_without_tokens_marks_partial(self):
        self.two_turns()
        self.assertTrue(self.send(self.fake, "", [], rebuild=True, summary=True).ok)
        del self.chat.turns[-2].meta["tokens_summary"]
        self.assertTrue(chat_tokens(self.chat)["partial"])

    def test_restored_view_without_aliases(self):
        self.two_turns()
        self.assertTrue(self.send(self.fake, "", [], rebuild=True, summary=True).ok)
        view = chat_view(self.chat)["turns"][-2]
        self.assertTrue(view["rebuild"])
        text = view["context_summary"]
        self.assertIn("`findPets` of PetRepository", text)
        self.assertIn("PetRepository.kt", text)
        for alias in ("fn1", "Cls1", "fn2"):
            self.assertNotIn(alias, text)
            self.assertNotIn(alias, json.dumps(view["context_summary_segments"]))
        # "summary" is still the summary of what was sent.
        self.assertIn("new", view["summary"])

    def test_retry_does_not_pay_for_the_summary_twice(self):
        self.two_turns()
        self.fake.main_mode = "500"
        result = self.send(self.fake, "", [], rebuild=True, summary=True)
        self.assertFalse(result.ok)
        self.assertEqual(self.fake.summaries(), 1)
        self.assertFalse(self.chat.turns[-2].meta.get("rebuild"))
        self.fake.main_mode = "ok"
        result = self.send(self.fake, "", [], rebuild=True, summary=True)
        self.assertTrue(result.ok, result.error)
        self.assertEqual(self.fake.summaries(), 1)
        self.assertEqual(self.chat.turns[-2].meta["summary"], AI_SUMMARY.strip())
        self.assertEqual(api._PENDING_SUMMARIES, {})

    def test_leaks_in_the_summary_block_without_force(self):
        self.two_turns()
        # The model "writes" a real name (which the human used in their
        # message): the scan sees it in the rebuild.
        original = self.fake.response

        def with_leak():
            status, data = original()
            if self.fake.is_summary(self.fake.received[-1]):
                data["choices"][0]["message"]["content"] += "\nSee findPets."
            return status, data
        self.fake.response = with_leak
        result = self.send(self.fake, "", [], rebuild=True, summary=True)
        self.assertFalse(result.ok)
        self.assertEqual(result.error["code"], ErrorCode.LEAKS_DETECTED)
        self.assertTrue(result.report.errors)
        self.assertEqual(len(self.fake.received), 3)
        # With force the already paid summary is reused.
        result = send_turn_api(
            self.chat, "", [], None, config_for(self.fake), self.home,
            force=True, rebuild=True, store=self.store, summary=True,
        )
        self.assertTrue(result.ok, result.error)
        self.assertEqual(self.fake.summaries(), 1)

    def test_without_history_no_summary_is_requested(self):
        # A rebuild as the first send has nothing to summarize.
        result = self.send(self.fake, "hello", [], rebuild=True, summary=True)
        self.assertTrue(result.ok, result.error)
        self.assertEqual(self.fake.summaries(), 0)
        self.assertNotIn("summary", self.chat.turns[-2].meta)


class TestSummaryServer(BaseServerApi):
    def test_rebuild_with_and_without_summary(self):
        api._PENDING_SUMMARIES.clear()
        chat = self.post("/api/chats", {"title": "t", "goal": "improve findPets", "terms": []})
        path = "/api/chats/%s/" % chat["id"]
        self.assertTrue(self.post(path + "send", INPUT_DOC)["ok"])
        # Client without the field: same as today, a single call.
        self.assertTrue(self.post(path + "rebuild", {"message": "", "fragments": []})["ok"])
        self.assertEqual(len(self.fake.received), 2)
        rebuilt = self.post(path + "rebuild",
                            {"message": "", "fragments": [], "summary": True})
        self.assertTrue(rebuilt["ok"], rebuilt)
        self.assertEqual(len(self.fake.received), 4)
        self.assertIn(SUMMARY_TITLE, self.fake.received[3]["raw"])
        view = self.get("/api/chats/" + chat["id"])
        self.assertIn("context_summary", view["turns"][4])
        self.assertNotIn("context_summary", view["turns"][2])
        self.assertIn("findPets", view["turns"][4]["context_summary"])


if __name__ == "__main__":
    unittest.main()
