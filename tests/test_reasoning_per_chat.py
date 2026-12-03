"""Reasoning level per chat.

Settings keeps the per-model reasoning_effort as the default level; each
chat may carry its own override (chat JSON "reasoning_effort": low, medium
or high; absent = the model's default). The composer shows a compact
picker next to the model selector; the draft sends its level with the
first message and a created chat saves it with service.set_reasoning. The main send uses the override; the
automatic title request keeps its own setting.
"""

from __future__ import annotations

import json
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from service_base import FakeProviderService  # noqa: E402
from test_api import INPUT_DOC, BaseApi, config_for  # noqa: E402
from test_auto_title import is_title  # noqa: E402

from codeveil.chat.api import send_turn_api  # noqa: E402
from codeveil.chat.chats import Chat, ChatError, chat_reasoning  # noqa: E402
from codeveil.configuration.config import REASONING_EFFORT  # noqa: E402
from codeveil.errors import ErrorCode  # noqa: E402
from codeveil.chat.turns import Fragment  # noqa: E402
from codeveil.chat.views import chat_view  # noqa: E402
from i18n_dicts import load_locale, locale_codes  # noqa: E402


class TestChatField(BaseApi):
    def test_absent_by_default(self):
        self.assertIsNone(self.chat.reasoning_effort)
        self.assertNotIn("reasoning_effort", json.loads(self.chat.to_json()))
        self.assertIsNone(chat_view(self.chat)["reasoning_effort"])

    def test_set_round_trip(self):
        self.chat.reasoning_effort = "high"
        self.store.save(self.chat)
        loaded = self.store.load(self.chat.id)
        self.assertEqual(loaded.reasoning_effort, "high")
        self.assertEqual(json.loads(self.chat_json())["reasoning_effort"], "high")
        self.assertEqual(chat_view(loaded)["reasoning_effort"], "high")

    def test_old_chat_json_without_the_field(self):
        data = json.loads(self.chat.to_json())
        data.pop("reasoning_effort", None)
        chat = Chat.from_json(json.dumps(data))
        self.assertIsNone(chat.reasoning_effort)

    def test_broken_value_on_disk_is_no_override(self):
        for value in ("turbo", 3, ["high"], "default", ""):
            data = json.loads(self.chat.to_json())
            data["reasoning_effort"] = value
            self.assertIsNone(Chat.from_json(json.dumps(data)).reasoning_effort, value)

    def test_validation(self):
        for value in (None, "", "default"):
            self.assertIsNone(chat_reasoning(value))
        for value in ("low", "medium", "high"):
            self.assertEqual(chat_reasoning(value), value)
        for value in ("turbo", "HIGH", 3, True, ["low"]):
            with self.assertRaises(ChatError) as error:
                chat_reasoning(value)
            self.assertEqual(error.exception.code, ErrorCode.INVALID_CHAT_REASONING)


class TestSendPath(BaseApi):
    def send_with(self, fake, model_effort=None):
        config = config_for(fake)
        if model_effort:
            config["providers"][0]["models"][0]["reasoning_effort"] = model_effort
        result = send_turn_api(self.chat, "check fn1", [Fragment("PetRepository.kt", "class A")],
                               None, config, self.home, store=self.store)
        self.assertTrue(result.ok, result.error)
        return fake.received[-1]["body"]

    def test_without_override_the_model_default_applies(self):
        fake = self.provider()
        self.assertNotIn("reasoning_effort", self.send_with(fake))
        self.assertEqual(self.send_with(fake, "low")["reasoning_effort"], "low")

    def test_override_replaces_the_model_default(self):
        fake = self.provider()
        self.chat.reasoning_effort = "high"
        self.assertEqual(self.send_with(fake)["reasoning_effort"], "high")
        self.chat.reasoning_effort = "medium"
        self.assertEqual(self.send_with(fake, "low")["reasoning_effort"], "medium")
        # The override is kept on the chat after the send.
        self.assertEqual(self.store.load(self.chat.id).reasoning_effort, "medium")

    def test_override_on_anthropic(self):
        fake = self.provider(kind="anthropic")
        self.chat.reasoning_effort = "low"
        body = self.send_with(fake)
        self.assertEqual(body["thinking"], {"type": "enabled", "budget_tokens": 1024})


class TestReasoningService(FakeProviderService):
    def new_chat(self):
        return self.call(self.service.create_chat, {"title": "t"})

    def test_set_and_clear(self):
        chat = self.new_chat()
        self.assertIsNone(chat["reasoning_effort"])
        before = self.read_chat(chat["id"])["updated"]
        data = self.call(self.service.set_reasoning, chat["id"], {"reasoning_effort": "high"})
        self.assertEqual(data, {"ok": True, "reasoning_effort": "high"})
        self.assertEqual(self.call(self.service.load_chat, chat["id"])["reasoning_effort"], "high")
        # A setting, not activity.
        self.assertEqual(self.read_chat(chat["id"])["updated"], before)
        for clear in ({"reasoning_effort": None}, {"reasoning_effort": "default"}, {}):
            self.call(self.service.set_reasoning, chat["id"], {"reasoning_effort": "low"})
            data = self.call(self.service.set_reasoning, chat["id"], clear)
            self.assertIsNone(data["reasoning_effort"])
            self.assertNotIn("reasoning_effort", self.read_chat(chat["id"]))

    def test_invalid_value(self):
        chat = self.new_chat()
        data = self.call(self.service.set_reasoning, chat["id"], {"reasoning_effort": "turbo"}, expected=400)
        self.assertEqual(data["error"]["code"], ErrorCode.INVALID_CHAT_REASONING)
        self.assertIsNone(self.call(self.service.load_chat, chat["id"])["reasoning_effort"])

    def test_archived_chat_is_read_only(self):
        chat = self.new_chat()
        self.call(self.service.archive, chat["id"])
        data = self.call(self.service.set_reasoning, chat["id"], {"reasoning_effort": "high"}, expected=400)
        self.assertEqual(data["error"]["code"], ErrorCode.CHAT_ARCHIVED)

    def test_send_uses_the_saved_level(self):
        chat = self.new_chat()
        self.call(self.service.set_reasoning, chat["id"], {"reasoning_effort": "medium"})
        data = self.call(self.service.send, chat["id"], dict(INPUT_DOC))
        self.assertTrue(data["ok"], data)
        self.assertEqual(self.fake.received[-1]["body"]["reasoning_effort"], "medium")

    def test_draft_sends_its_level_with_the_first_message(self):
        self.service.config["auto_title"] = True
        data = self.call(self.service.draft_send, dict(INPUT_DOC, reasoning_effort="high"))
        self.assertTrue(data["ok"], data)
        self.assertEqual(self.call(self.service.load_chat, data["chat_id"])["reasoning_effort"], "high")
        # Wait until the title is written, so nothing writes during cleanup.
        deadline = time.monotonic() + 5
        while (self.call(self.service.chat_title, data["chat_id"])["title_auto"]
               and time.monotonic() < deadline):
            time.sleep(0.02)
        main = [r["body"] for r in self.fake.received if not is_title(r["body"])]
        titles = [r["body"] for r in self.fake.received if is_title(r["body"])]
        self.assertEqual([b["reasoning_effort"] for b in main], ["high"])
        # The automatic title request keeps its own setting.
        self.assertEqual(len(titles), 1)
        self.assertNotIn("reasoning_effort", titles[0])

    def test_draft_without_level_uses_the_model_default(self):
        data = self.call(self.service.draft_send, dict(INPUT_DOC, reasoning_effort=None))
        self.assertTrue(data["ok"], data)
        self.assertIsNone(self.call(self.service.load_chat, data["chat_id"])["reasoning_effort"])

    def test_draft_with_an_invalid_level_creates_nothing(self):
        for call in (self.service.draft_send, self.service.draft_preview):
            data = self.call(call, dict(INPUT_DOC, reasoning_effort="max"), expected=400)
            self.assertEqual(data["error"]["code"], ErrorCode.INVALID_CHAT_REASONING)
        self.assertFalse(os.path.isdir(os.path.join(self.home, "chats"))
                         and os.listdir(os.path.join(self.home, "chats")))


class TestLevelTexts(unittest.TestCase):
    def test_level_texts_in_every_dictionary(self):
        for code in locale_codes():
            words = load_locale(code)["messages"]
            for value in REASONING_EFFORT:
                self.assertIn("reasoning." + value, words, code)
            self.assertIn("{level}", words["reasoning.defaultWith"], code)
            self.assertIn("errors.invalid_chat_reasoning", words, code)


if __name__ == "__main__":
    unittest.main()
