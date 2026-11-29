"""Model reasoning: tolerant reading, saving and view."""

import unittest

from codeveil.chat import api
from codeveil.providers.client import _reasoning, _split_think
from codeveil.chat.views import chat_view

from test_api import BaseApi


def with_message(fake, change):
    """Applies change(data) to the fake provider response."""
    original = fake.response

    def response():
        status, data = original()
        change(data)
        return status, data

    fake.response = response
    return fake


def openai_field(key, value):
    return lambda data: data["choices"][0]["message"].__setitem__(key, value)


class TestReading(unittest.TestCase):
    def test_openai_reasoning_content_and_reasoning(self):
        for key in ("reasoning_content", "reasoning"):
            data = {"choices": [{"message": {"content": "x", key: "thinking"}}]}
            self.assertEqual(_reasoning("openai", data), "thinking")

    def test_absence_and_odd_data(self):
        self.assertIsNone(_reasoning("openai", {"choices": [{"message": {"content": "x"}}]}))
        self.assertIsNone(_reasoning("openai", {"choices": [{"message": {"reasoning": 5}}]}))
        self.assertIsNone(_reasoning("openai", {"choices": []}))
        self.assertIsNone(_reasoning("anthropic", {"content": [{"type": "text", "text": "x"}]}))

    def test_anthropic_thinking_ignores_redacted(self):
        data = {"content": [
            {"type": "thinking", "thinking": "one"},
            {"type": "redacted_thinking", "data": "xx"},
            {"type": "thinking", "thinking": "two"},
            {"type": "text", "text": "hello"},
        ]}
        self.assertEqual(_reasoning("anthropic", data), "one\n\ntwo")

    def test_think_only_at_the_start(self):
        self.assertEqual(_split_think("<think>a b</think>\nhello"), ("hello", "a b"))
        self.assertEqual(_split_think("hello <think>a</think>"), ("hello <think>a</think>", None))


class TestSend(BaseApi):
    def test_openai_saves_and_the_view_restores(self):
        fake = with_message(self.provider(), openai_field(
            "reasoning_content", "reviewing Cls1 and fn1"))
        result = self.send(fake)
        self.assertTrue(result.ok, result.error)
        meta = self.chat.turns[-1].meta
        self.assertEqual(meta["reasoning"], "reviewing Cls1 and fn1")
        view = chat_view(self.chat)["turns"][1]
        self.assertIn("reasoning", view)
        self.assertNotIn("Cls1", view["reasoning"])
        self.assertIn("PetRepository", view["reasoning"])
        self.assertNotIn("reasoning", chat_view(self.chat)["turns"][0])

    def test_think_in_content_is_split_from_the_text(self):
        def change(data):
            msg = data["choices"][0]["message"]
            msg["content"] = "<think>doubting</think>" + msg["content"]
        result = self.send(with_message(self.provider(), change))
        self.assertTrue(result.ok, result.error)
        self.assertEqual(self.chat.turns[-1].meta["reasoning"], "doubting")
        self.assertNotIn("<think>", self.chat.turns[-1].text)

    def test_anthropic(self):
        def change(data):
            data["content"].insert(0, {"type": "thinking", "thinking": "analyzing"})
        result = self.send(with_message(self.provider(kind="anthropic"), change))
        self.assertTrue(result.ok, result.error)
        self.assertEqual(self.chat.turns[-1].meta["reasoning"], "analyzing")

    def test_without_reasoning_there_is_no_key(self):
        result = self.send(self.provider())
        self.assertTrue(result.ok, result.error)
        self.assertNotIn("reasoning", self.chat.turns[-1].meta)
        self.assertNotIn("reasoning", chat_view(self.chat)["turns"][1])

    def test_size_cap(self):
        big = "a" * (api.MAX_REASONING + 5000)
        result = self.send(with_message(self.provider(), openai_field("reasoning", big)))
        self.assertTrue(result.ok, result.error)
        saved = self.chat.turns[-1].meta["reasoning"]
        self.assertLessEqual(len(saved), api.MAX_REASONING + 100)
        self.assertTrue(saved.endswith(api.REASONING_NOTICE))

    def test_does_not_dirty_pending(self):
        self.send(self.provider())
        without = chat_view(self.chat)["new_pending"]
        self.setUp()
        fake = with_message(self.provider(), openai_field(
            "reasoning_content", "thinking about NEW_Something and Something"))
        self.send(fake)
        view = chat_view(self.chat)
        self.assertEqual(view["new_pending"], without)
        self.assertEqual([b["version"] for b in view["blocks"]], [1])


if __name__ == "__main__":
    unittest.main()
