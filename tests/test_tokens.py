"""Tokens per turn and chat total (usage returned by the provider)."""

import json
import os
import shutil
import subprocess
import unittest

from types import SimpleNamespace

from codeveil.chat.chats import Turn
from codeveil.providers.client import extract_usage
from codeveil.web.server import WEB_DIR
from codeveil.chat.views import api_result_view, chat_view, chat_tokens

from i18n_dicts import node_prelude
from test_api import BaseApi

NODE = shutil.which("node")


class TestExtractUsage(unittest.TestCase):
    def test_openai(self):
        data = {"usage": {"prompt_tokens": 12480, "completion_tokens": 1203, "total_tokens": 1}}
        self.assertEqual(extract_usage("openai", data), {"input": 12480, "output": 1203})

    def test_anthropic_adds_cache_to_the_input(self):
        usage = {"input_tokens": 10, "output_tokens": 5,
                 "cache_creation_input_tokens": 100, "cache_read_input_tokens": 1000}
        self.assertEqual(extract_usage("anthropic", {"usage": usage}), {"input": 1110, "output": 5})
        self.assertEqual(extract_usage("anthropic", {"usage": {"input_tokens": 3, "output_tokens": 4}}),
                         {"input": 3, "output": 4})

    def test_invalid_cache_is_ignored(self):
        usage = {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": "x"}
        self.assertEqual(extract_usage("anthropic", {"usage": usage}), {"input": 10, "output": 5})

    def test_missing_or_odd_is_none(self):
        odd = [
            {}, {"usage": None}, {"usage": []}, {"usage": {}},
            {"usage": {"prompt_tokens": 5}},
            {"usage": {"prompt_tokens": "5", "completion_tokens": 1}},
            {"usage": {"prompt_tokens": -1, "completion_tokens": 1}},
            {"usage": {"prompt_tokens": 1.5, "completion_tokens": 1}},
            {"usage": {"prompt_tokens": True, "completion_tokens": 1}},
            {"usage": {"prompt_tokens": None, "completion_tokens": 1}},
        ]
        for data in odd:
            self.assertIsNone(extract_usage("openai", data), data)
        self.assertIsNone(extract_usage("anthropic", {"usage": {"input_tokens": 1}}))
        self.assertIsNone(extract_usage("openai", None))
        # A 0 reported by the provider is valid data.
        self.assertEqual(extract_usage("openai", {"usage": {"prompt_tokens": 0, "completion_tokens": 0}}),
                         {"input": 0, "output": 0})


def with_usage(fake, usage):
    original = fake.response

    def response():
        status, data = original()
        if usage is not None:
            data["usage"] = usage
        return status, data

    fake.response = response
    return fake


class TestSendWithTokens(BaseApi):
    def test_openai_saves_tokens_in_the_response(self):
        fake = with_usage(self.provider(), {"prompt_tokens": 12480, "completion_tokens": 1203})
        result = self.send(fake)
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.tokens, {"input": 12480, "output": 1203})
        response = self.chat.turns[-1]
        self.assertEqual(response.meta["tokens"], {"input": 12480, "output": 1203})
        self.assertNotIn("tokens", self.chat.turns[0].meta)
        self.assertIn('"tokens"', self.chat_json())
        self.assertEqual(api_result_view(result)["tokens"], {"input": 12480, "output": 1203})
        view = chat_view(self.chat)
        self.assertEqual(view["turns"][1]["tokens"], {"input": 12480, "output": 1203})
        self.assertEqual(view["tokens"], {"input": 12480, "output": 1203, "partial": False})

    def test_anthropic(self):
        fake = with_usage(self.provider(kind="anthropic"),
                          {"input_tokens": 20, "output_tokens": 7, "cache_read_input_tokens": 80})
        result = self.send(fake)
        self.assertTrue(result.ok, result.error)
        self.assertEqual(self.chat.turns[-1].meta["tokens"], {"input": 100, "output": 7})

    def test_without_usage_saves_nothing(self):
        result = self.send(self.provider())
        self.assertTrue(result.ok, result.error)
        self.assertIsNone(result.tokens)
        self.assertNotIn("tokens", self.chat.turns[-1].meta)
        self.assertNotIn("tokens", chat_view(self.chat)["turns"][1])
        self.assertIsNone(chat_view(self.chat)["tokens"])

    def test_partial_total_if_a_turn_is_missing(self):
        self.send(with_usage(self.provider(), {"prompt_tokens": 100, "completion_tokens": 10}))
        self.send(self.provider(), message="let us continue with something else")
        self.send(with_usage(self.provider(), {"prompt_tokens": 50, "completion_tokens": 5}),
                  message="and one more")
        self.assertEqual(chat_view(self.chat)["tokens"],
                         {"input": 150, "output": 15, "partial": True})


def turn(n, role, tokens=None):
    meta = {"tokens": tokens} if tokens is not None else {}
    return Turn(n=n, role=role, text="x", at="2026-11-22T00:00:00", meta=meta)


class TestChatTotal(unittest.TestCase):
    def chat(self, turns):
        return SimpleNamespace(turns=turns)

    def test_empty_is_none(self):
        self.assertIsNone(chat_tokens(self.chat([])))
        self.assertIsNone(chat_tokens(self.chat([turn(1, "message"), turn(2, "response")])))

    def test_mixed(self):
        chat = self.chat([
            turn(1, "message"), turn(2, "response", {"input": 10, "output": 2}),
            turn(3, "message"), turn(4, "response"),
            turn(5, "message"), turn(6, "response", {"input": 30, "output": 3}),
        ])
        self.assertEqual(chat_tokens(chat), {"input": 40, "output": 5, "partial": True})

    def test_complete_is_not_partial(self):
        chat = self.chat([turn(1, "response", {"input": 1, "output": 0})])
        self.assertEqual(chat_tokens(chat), {"input": 1, "output": 0, "partial": False})

    def test_corrupt_data_does_not_count(self):
        chat = self.chat([turn(1, "response", {"input": "9", "output": 1}),
                          turn(2, "response", "odd")])
        self.assertIsNone(chat_tokens(chat))


NODE_SCRIPT = r"""
const fs = require("fs");
const vm = require("vm");
const ctx = {};
vm.createContext(ctx);
for (const path of process.argv.slice(1)) { vm.runInContext(fs.readFileSync(path, "utf8"), ctx); }
console.log(vm.runInContext(`JSON.stringify([
  tokensText({input: 12480, output: 1203}),
  tokensText({input: 0, output: 999}),
  tokensText({input: 1234567, output: 12}),
  tokensText(null)
])`, ctx));
"""


class TestPage(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(str(WEB_DIR), name), encoding="utf-8") as handle:
            return handle.read()

    @unittest.skipUnless(NODE, "node is not installed")
    def test_thousands_separator_format(self):
        output = subprocess.run(
            [NODE, "-e", NODE_SCRIPT] + node_prelude() + [os.path.join(str(WEB_DIR), "core.js")],
            capture_output=True, check=True,
        ).stdout.decode("utf-8")
        self.assertEqual(json.loads(output), [
            "input 12.480 \u00b7 output 1.203",
            "input 0 \u00b7 output 999",
            "input 1.234.567 \u00b7 output 12",
            "",
        ])

    def test_page_shows_the_total_in_the_icon(self):
        chats = self.read("chats.js")
        self.assertIn("updateTokens()", chats)
        self.assertIn("chat.tokens", chats)
        self.assertIn("total.input", chats)
        self.assertIn("total.output", chats)
        self.assertIn("total.partial", chats)
        html = self.read("index.html")
        self.assertIn('id="btn-tokens"', html)
        self.assertNotIn('id="chat-tokens"', html)
        # The breakdown lives in the popover: there is no note under each response anymore.
        self.assertNotIn("turn.tokens", self.read("timeline.js"))
