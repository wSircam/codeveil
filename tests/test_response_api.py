"""Api mode response in the page: restoration warnings, pending NEW_
names and AI requests (api chats).

Fictional domain: a pet shop (see test_api.py).
"""

from __future__ import annotations

import json
import unittest

from codeveil.folder_mode import Fragment
from codeveil.response import restore_response
from codeveil.views import chat_view

from test_api import KEY, BaseApi


def openai_response(text):
    """Response function for FakeProvider with a fixed text."""
    return lambda: (200, {"choices": [{"message": {"role": "assistant", "content": text}}]})


WITH_WARNINGS = (
    "I reviewed Cls9 and also Cls1Impl in fn1.\n\n"
    "File: Cls7.kt\n"
    "```kotlin\n"
    "fun fn1() {\n"
    "    ...\n"
    "}\n"
    "```\n"
    "```kotlin\n"
    "val x = Cls9()\n"
    "```\n"
    "Again Cls9."
)


class TestRestorationWarnings(BaseApi):
    """The warnings of restore_prose / restore_code reach the view."""

    def send_text(self, text):
        fake = self.provider()
        fake.response = openai_response(text)
        result = self.send(fake)
        self.assertTrue(result.ok, result.error)
        return result

    def test_restore_gathers_warnings(self):
        result = self.send_text(WITH_WARNINGS)
        warnings = result.response["warnings"]
        self.assertIn("unknown alias: Cls9", warnings)
        self.assertIn("compound name: Cls1Impl (maybe PetRepositoryImpl)", warnings)
        self.assertIn("unknown file: Cls7.kt", warnings)
        self.assertTrue(any(a.startswith("Cls7.kt: incomplete code (line 2)") for a in warnings), warnings)
        self.assertIn("code block: unknown alias: Cls9", warnings)
        # No duplicates (Cls9 appears twice in the prose).
        self.assertEqual(len(warnings), len(set(warnings)))

    def test_warnings_in_chat_view(self):
        self.send_text(WITH_WARNINGS)
        view = chat_view(self.chat)
        self.assertEqual(view["turns"][0].get("warnings"), None)
        warnings = view["turns"][1]["warnings"]
        self.assertIn("unknown alias: Cls9", warnings)
        self.assertNotIn(KEY, json.dumps(view))

    def test_no_warnings_empty_list(self):
        result = self.send_text("Done, `fn1` in Cls1 stays the same.")
        self.assertEqual(result.response["warnings"], [])
        self.assertEqual(chat_view(self.chat)["turns"][1]["warnings"], [])

    def test_restore_without_map_does_not_fail(self):
        from codeveil.mapping import Mapping

        restored = restore_response("use Cls3 and STR_9\n```\nval y = \"STR_9\"\n```", Mapping())
        self.assertIn("unknown alias: Cls3", restored["warnings"])
        self.assertIn("code block: unknown alias: STR_9", restored["warnings"])


R1_NEW = (
    "I add NEW_validate and NEW_only.\n\n"
    "File: Cls1.kt\n```kotlin\nfun NEW_validate() = 1\n```\n"
)
R2_NEW = (
    "Use NEW_validate again; NEW_only too and NEW_other.\n"
    "```kotlin\nval NEW_other = 2\n```\n"
    "File: NEW_Helper.kt\n```kotlin\nobject NEW_Helper\n```"
)


class TestPendingNew(BaseApi):
    """Only real files, or "mentioned in response N"."""

    def send_two(self):
        fake = self.provider()
        fake.response = openai_response(R1_NEW)
        self.assertTrue(self.send(fake).ok)
        fake.response = openai_response(R2_NEW)
        self.assertTrue(self.send(fake, "continue", []).ok)

    def test_files_and_mentions(self):
        self.send_two()
        pending = chat_view(self.chat)["new_pending"]
        self.assertEqual(pending, {
            "NEW_validate": ["PetRepository.kt"],
            "NEW_only": ["mentioned in responses 1 and 2"],
            "NEW_other": ["mentioned in response 2"],
            "NEW_Helper": ["NEW_Helper.kt"],
        })
        for places in pending.values():
            self.assertNotIn("response", places)
            self.assertEqual(len(places), len(set(places)))

    def test_human_file_and_resolved(self):
        code = "class PetRepository {\n    fun NEW_validate() = 0\n}"
        fake = self.provider()
        fake.response = openai_response("I use NEW_validate and NEW_only.")
        self.assertTrue(self.send(fake, fragments=[Fragment("PetRepository.kt", code)]).ok)
        self.chat.resolved_new.append("NEW_only")
        self.assertEqual(chat_view(self.chat)["new_pending"],
                         {"NEW_validate": ["PetRepository.kt"]})

    def test_mention(self):
        from codeveil.response import mention

        self.assertEqual(mention([3]), "mentioned in response 3")
        self.assertEqual(mention([1, 2, 4]), "mentioned in responses 1, 2 and 4")


class TestRequests(unittest.TestCase):
    """Extractor of the questions of the last response."""

    def test_extractor(self):
        from codeveil.response import extract_requests

        text = (
            "## Doubts?\n\n"
            "Change done. Can you send me `search`?\n\n"
            "A long paragraph that continues\non another line and asks something?\n\n"
            "- Do you use Retrofit 2?\n"
            "- another thing\n"
            "  that continues here?\n"
            "1. **Do you confirm the name?**\n"
            "2. It is not a question.\n"
            "This not?, ends in a period.\n\n"
            "- Do you use Retrofit 2?"
        )
        segments = [
            {"type": "text", "text": text},
            {"type": "code", "lang": "kotlin", "name": "", "code": "val x = y?"},
            {"type": "text", "text": "(do you see it well?)"},
        ]
        self.assertEqual(extract_requests(segments), [
            "Doubts?",
            "Change done. Can you send me `search`?",
            "A long paragraph that continues on another line and asks something?",
            "Do you use Retrofit 2?",
            "another thing that continues here?",
            "Do you confirm the name?",
            "(do you see it well?)",
        ])
        self.assertEqual(extract_requests([]), [])
        self.assertEqual(extract_requests([{"type": "text", "text": "No questions."}]), [])


class TestRequestsInView(BaseApi):
    def test_only_last_response(self):
        fake = self.provider()
        fake.response = openai_response("Can you pass me Cls1?")
        self.assertTrue(self.send(fake).ok)
        self.assertEqual(chat_view(self.chat)["pending_requests"],
                         ["Can you pass me PetRepository?"])
        fake.response = openai_response("Done.\n\n- Do you want tests for fn1?")
        self.assertTrue(self.send(fake, "continue", []).ok)
        self.assertEqual(chat_view(self.chat)["pending_requests"],
                         ["Do you want tests for findPets?"])

    def test_without_responses(self):
        self.assertEqual(chat_view(self.chat)["pending_requests"], [])


if __name__ == "__main__":
    unittest.main()
