"""Automatic title of a new chat (auto_title.py).

Fake provider of test_api: the title request is recognized by its system
message (templates/title_api.md) and answered with a title in aliases;
the main call takes a little while to check that the title is requested
in parallel.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import unittest

import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from raw_network import raw_network_values  # noqa: E402
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import (  # noqa: E402
    AI_RESPONSE, CODE, MESSAGE, REAL_NAMES, BaseApi, FakeProvider, config_for,
)
from service_base import FakeProviderService  # noqa: E402
from test_api import INPUT_DOC, KEY  # noqa: E402
from keyring_stub import put_key  # noqa: E402

from codeveil.chat import auto_title as title_module  # noqa: E402
from codeveil.chat.api import send_turn_api  # noqa: E402
from codeveil.errors import ErrorCode  # noqa: E402
from codeveil.chat.turns import Fragment  # noqa: E402
from codeveil.chat.auto_title import (  # noqa: E402
    LOCAL_TITLE_CHARS, LOCAL_TITLE_WORDS, MAX_TITLE, AutoTitle, clean_title, local_title,
)

# Local fallback title of MESSAGE: its first words, real names included.
LOCAL_TITLE = "in findPets add an age filter\u2026"
from codeveil.chat.views import chat_view  # noqa: E402

TITLE_START = "Write a short title"


def is_title(body) -> bool:
    if "system" in body:
        return str(body["system"]).startswith(TITLE_START)
    return str(body["messages"][0]["content"]).startswith(TITLE_START)


class FakeTitleProvider(FakeProvider):
    """Answers the title or the response depending on the request; the
    main call takes `main_delay` seconds."""

    def __init__(self, title='"Filter by age in `fn1`."', title_mode="ok",
                 title_usage=None, main_delay=0.4, **kwargs):
        super().__init__(**kwargs)
        self.title, self.title_mode, self.title_usage = title, title_mode, title_usage
        self.main_delay = main_delay
        self.local = threading.local()
        self.arrivals = []

    def stream(self, body):
        title = is_title(body)
        self.local.title = title
        self.arrivals.append(("title" if title else "main", time.monotonic()))
        if not title and self.main_delay:
            time.sleep(self.main_delay)
        return None

    def response(self):
        if not getattr(self.local, "title", False):
            return super().response()
        if self.title_mode == "500":
            return 500, {"error": "failure"}
        if self.kind == "anthropic":
            return 200, {"content": [{"type": "text", "text": self.title}]}
        data = {"choices": [{"message": {"role": "assistant", "content": self.title}}]}
        if self.title_usage:
            data["usage"] = self.title_usage
        return 200, data

    def title_requests(self):
        return [r for r in self.received if is_title(r["body"])]


class BaseTitle(BaseApi):
    def setUp(self):
        super().setUp()
        self.chat.title = "New chat"
        self.chat.title_auto = True
        self.store.save(self.chat)
        self.lock = threading.Lock()

    def fake(self, **kwargs):
        fake = FakeTitleProvider(kind=kwargs.pop("kind", self.kind), **kwargs)
        self.addCleanup(fake.close)
        put_key(self.home, "fake", KEY, config_for(fake)["providers"][0])
        return fake

    def send_with_title(self, fake, message=MESSAGE, force=False, finish=True):
        title = AutoTitle(self.store, self.lock, self.chat.id)
        result = send_turn_api(
            self.chat, message, [Fragment("PetRepository.kt", CODE)], None,
            config_for(fake), self.home, force=force, store=self.store, title=title,
        )
        if finish:
            title.finish(result.ok)
            title.wait(10)
        return result, title


class TestAutoTitle(BaseTitle):
    def test_requested_in_parallel_and_restored(self):
        fake = self.fake()
        result, title = self.send_with_title(fake)
        self.assertTrue(result.ok, result.error)
        arrivals = dict(fake.arrivals)
        # The title arrived while the main call was still waiting.
        self.assertLess(arrivals["title"], arrivals["main"] + fake.main_delay)
        chat = self.store.load(self.chat.id)
        self.assertEqual(chat.title, "Filter by age in findPets")
        self.assertFalse(chat.title_auto)

    def test_only_obfuscated_message_and_alias_names(self):
        fake = self.fake()
        _, title = self.send_with_title(fake)
        requests = fake.title_requests()
        self.assertEqual(len(requests), 1)
        raw = requests[0]["raw"]
        self.assert_no_real(raw)
        self.assertIn("`fn1`", raw)
        self.assertIn("Files: Cls1.kt", raw)
        # None of the code: neither the class body nor the literal text.
        user = title.request[1][0]["content"]
        for piece in ("class Cls1", "fun fn1", "STR_1", "```", "package"):
            self.assertNotIn(piece, user)
        self.assertNotIn("class Cls1", raw)
        self.assertEqual(title.request[1][0]["role"], "user")
        self.assertNotIn("max_tokens", requests[0]["body"])  # openai: not sent

    def test_the_title_request_sends_nothing_the_main_request_does_not(self):
        """Every line of the title message is already in the main request
        (the obfuscated message and alias file names), so the title call can
        never carry something the human did not review for the send."""
        fake = self.fake()
        self.send_with_title(fake)
        title = fake.title_requests()[0]["body"]
        main = [r["body"] for r in fake.received if not is_title(r["body"])][0]
        main_text = json.dumps(main, ensure_ascii=False)
        user = title["messages"][-1]["content"]
        self.assertTrue(user.startswith("Message:\n"))
        message, _, files = user[len("Message:\n"):].partition("\n\nFiles: ")
        self.assertIn(json.dumps(message, ensure_ascii=False)[1:-1], main_text)
        for alias in files.split(", "):
            self.assertIn(alias, main_text)
        for real in REAL_NAMES:
            self.assertNotIn(real, json.dumps(title, ensure_ascii=False))

    def test_does_not_overwrite_a_manual_title(self):
        fake = self.fake()
        result, title = self.send_with_title(fake, finish=False)
        self.assertTrue(result.ok)
        chat = self.store.load(self.chat.id)
        chat.title, chat.title_auto = "My title", False
        self.store.save(chat)
        title.finish(True)
        title.wait(10)
        self.assertEqual(self.store.load(self.chat.id).title, "My title")

    def test_failure_or_empty_title_uses_the_local_title(self):
        for mode, text in (("500", "x"), ("ok", "   \n "), ("ok", '"**"')):
            with self.subTest(mode=mode, text=text):
                self.setUp()
                fake = self.fake(title_mode=mode, title=text)
                with self.assertLogs(title_module._log, "INFO") as logs:
                    result, _ = self.send_with_title(fake)
                self.assertTrue(result.ok, result.error)
                chat = self.store.load(self.chat.id)
                self.assertEqual(chat.title, LOCAL_TITLE)
                self.assertFalse(chat.title_auto)
                self.assertEqual(len(chat.turns), 2)
                # A blank answer is an empty-response error of the client;
                # "**" arrives fine but cleans to an empty title.
                reason = "empty title" if text == '"**"' else "call failed"
                self.assertTrue(any(reason in line for line in logs.output), logs.output)
                # The log line carries no message content.
                self.assertFalse(any("findPets" in line for line in logs.output))

    def test_ai_title_wins_over_the_local_title(self):
        fake = self.fake()
        self.send_with_title(fake)
        self.assertEqual(self.store.load(self.chat.id).title, "Filter by age in findPets")

    def test_files_only_uses_the_real_file_name(self):
        fake = self.fake(title_mode="500")
        result, _ = self.send_with_title(fake, message="")
        self.assertTrue(result.ok, result.error)
        self.assertEqual(self.store.load(self.chat.id).title, "PetRepository.kt")

    def test_local_title_does_not_overwrite_a_manual_title(self):
        fake = self.fake(title_mode="500")
        result, title = self.send_with_title(fake, finish=False)
        self.assertTrue(result.ok)
        chat = self.store.load(self.chat.id)
        chat.title, chat.title_auto = "My title", False
        self.store.save(chat)
        title.finish(True)
        title.wait(10)
        self.assertEqual(self.store.load(self.chat.id).title, "My title")

    def test_failed_send_applies_nothing(self):
        fake = self.fake(mode="500")
        result, _ = self.send_with_title(fake)
        self.assertFalse(result.ok)
        chat = self.store.load(self.chat.id)
        self.assertEqual((chat.title, chat.title_auto, chat.turns), ("New chat", True, []))

    @raw_network_values

    def test_forced_leaks_do_not_request_a_title(self):
        fake = self.fake()
        result, title = self.send_with_title(
            fake, message=MESSAGE + " at 192.168.10.20", force=True)
        self.assertTrue(result.ok, result.error)
        self.assertTrue(result.report.errors)
        self.assertIsNone(title.request)
        self.assertEqual(fake.title_requests(), [])
        chat = self.store.load(self.chat.id)
        # Local title from the REAL message (never the obfuscated `fn1`).
        self.assertEqual(chat.title, LOCAL_TITLE)
        self.assertNotIn("fn1", chat.title)
        self.assertFalse(chat.title_auto)

    def test_request_scan_blocks_the_title(self):
        def with_leak(text, work, message, report, prose):
            report.errors.append("simulated leak")

        fake = self.fake()
        with mock.patch.object(title_module, "_scan_written_text", side_effect=with_leak) as scan,                 self.assertLogs(title_module._log, "INFO") as logs:
            result, title = self.send_with_title(fake)
        self.assertTrue(result.ok)
        self.assertTrue(scan.called)
        self.assertIn(TITLE_START, scan.call_args[0][0])
        self.assertIsNone(title.request)
        self.assertEqual(fake.title_requests(), [])
        self.assertTrue(any("leaks" in line for line in logs.output), logs.output)
        self.assertEqual(self.store.load(self.chat.id).title, LOCAL_TITLE)

    def test_title_tokens_add_to_the_chat(self):
        fake = self.fake(title_usage={"prompt_tokens": 30, "completion_tokens": 5})
        self.send_with_title(fake)
        chat = self.store.load(self.chat.id)
        self.assertEqual(chat.turns[0].meta["tokens_title"], {"input": 30, "output": 5})
        # The main response carries no usage: partial total with the title.
        self.assertEqual(chat_view(chat)["tokens"], {"input": 30, "output": 5, "partial": True})


class TestTitleAnthropic(BaseTitle):
    kind = "anthropic"

    def test_low_max_tokens(self):
        fake = self.fake()
        self.send_with_title(fake)
        request = fake.title_requests()[0]["body"]
        self.assertEqual(request["max_tokens"], title_module.MAX_TITLE_TOKENS)
        self.assertNotIn("thinking", request)
        self.assertEqual(self.store.load(self.chat.id).title, "Filter by age in findPets")


class TestClean(unittest.TestCase):
    def test_cleaning(self):
        cases = {
            '"Filter by age"': "Filter by age",
            "Title: **Fix login**.": "Fix login",
            "# Review `Cls1`\nsecond line": "Review Cls1",
            "\n\n- Improve   the   list  \n": "Improve the list",
            "\u201cFix failure\u201d": "Fix failure",
            "": "",
            "  ": "",
        }
        for text, expected in cases.items():
            self.assertEqual(clean_title(text), expected, text)

    def test_local_title(self):
        self.assertEqual(local_title(MESSAGE), LOCAL_TITLE)
        self.assertEqual(len(LOCAL_TITLE.rstrip("\u2026").split()), LOCAL_TITLE_WORDS)
        self.assertEqual(local_title("Fix the login bug"), "Fix the login bug")  # not cut: no ellipsis
        self.assertEqual(local_title("one two three four five six seven"),
                         "one two three four five six\u2026")
        self.assertEqual(local_title("one two three four five six"), "one two three four five six")
        # The character cap wins over the word cap, and cuts at a word.
        long_words = local_title("internationalization configuration documentation "
                                 "implementation extraordinary")
        self.assertEqual(long_words,
                         "internationalization configuration documentation\u2026")
        self.assertLessEqual(len(long_words.rstrip("\u2026")), LOCAL_TITLE_CHARS)
        self.assertEqual(local_title("**Fix the login.**\nmore details"), "Fix the login")
        self.assertEqual(local_title("  \n ", "Main.kt"), "Main.kt")
        self.assertEqual(local_title("", ""), "")
        self.assertEqual(local_title("x" * 200), "x" * LOCAL_TITLE_CHARS + "\u2026")

    def test_cap(self):
        long_title = clean_title("word " * 30)
        self.assertLessEqual(len(long_title), MAX_TITLE)
        self.assertFalse(long_title.endswith(" "))
        self.assertLessEqual(len(clean_title("x" * 200)), MAX_TITLE)


class TestTitleService(FakeProviderService):
    """The draft sent by the UI gets its title."""

    auto_title = True

    def wait_for_title(self, chat_id):
        for _ in range(100):
            data = self.call(self.service.chat_title, chat_id)
            if not data["title_auto"]:
                return data
            time.sleep(0.05)
        self.fail("the title did not arrive")

    def test_draft_gets_a_title(self):
        data = self.call(self.service.draft_send, dict(INPUT_DOC))
        self.assertTrue(data["ok"], data)
        title = self.wait_for_title(data["chat_id"])
        # The fake provider also answers AI_RESPONSE to the title request:
        # it is cleaned to its first line, restored and capped.
        expected = clean_title(AI_RESPONSE.split("\n")[0].replace("fn1", "findPets")
                               .replace("Cls1", "PetRepository"))
        self.assertEqual(title["title"], expected)
        chat = self.call(self.service.load_chat, data["chat_id"])
        self.assertEqual(chat["title"], title["title"])
        self.assertFalse(chat["title_auto"])
        for name in REAL_NAMES:
            self.assertNotIn(name, self.fake.received[0]["raw"] + self.fake.received[1]["raw"])

    def test_edit_turns_off_the_automatic_title(self):
        chat = self.call(self.service.create_chat, {"mode": "api"})
        self.assertEqual((chat["title"], chat["title_auto"]), ("New chat", True))
        # Saving without changing the name (only the goal) does not turn it off.
        chat = self.call(self.service.edit_chat, chat["id"], {"title": "New chat", "goal": "g"})
        self.assertTrue(chat["title_auto"])
        chat = self.call(self.service.edit_chat, chat["id"], {"title": "Mine", "goal": "g"})
        self.assertFalse(chat["title_auto"])
        # With a manual title, the first send does not request a title.
        self.call(self.service.send, chat["id"], dict(INPUT_DOC))
        self.assertEqual(len(self.fake.received), 1)
        self.assertEqual(self.call(self.service.chat_title, chat["id"])["title"], "Mine")


class TestTitleSettingOff(FakeProviderService):
    """With auto_title off the first send makes no title request."""

    auto_title = True  # on by default; the test that turns it off says so

    def test_no_title_request_and_manual_rename_works(self):
        self.service.config = dict(self.service.config, auto_title=False)
        data = self.call(self.service.draft_send, dict(INPUT_DOC))
        self.assertTrue(data["ok"], data)
        time.sleep(0.3)
        self.assertEqual(len(self.fake.received), 1)
        self.assertFalse(any(is_title(r["body"]) for r in self.fake.received))
        chat = self.call(self.service.load_chat, data["chat_id"])
        self.assertEqual((chat["title"], chat["title_auto"]), ("New chat", True))
        renamed = self.call(self.service.edit_chat, chat["id"], {"title": "Mine", "goal": ""})
        self.assertEqual((renamed["title"], renamed["title_auto"]), ("Mine", False))

    def test_on_by_default(self):
        self.assertTrue(self.call(self.service.config_json)["auto_title"])
        data = self.call(self.service.draft_send, dict(INPUT_DOC))
        for _ in range(100):
            if not self.call(self.service.chat_title, data["chat_id"])["title_auto"]:
                break
            time.sleep(0.05)
        self.assertEqual(len(self.fake.received), 2)


if __name__ == "__main__":
    unittest.main()
