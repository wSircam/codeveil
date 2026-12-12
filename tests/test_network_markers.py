"""Network values typed in prose become markers (URL_1, EMAIL_1, IP_1,
HOST_1) kept in the chat map: the send is not blocked, the AI never sees
the value, and the answer gets it back."""

from __future__ import annotations

import copy
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import BaseApi  # noqa: E402

from codeveil.chat.api import preview_turn_api  # noqa: E402
from codeveil.chat.turns import Fragment  # noqa: E402
from codeveil.core.mapping import Mapping  # noqa: E402
from codeveil.core.restore import restore_prose  # noqa: E402
from codeveil.core.textproc import network_values  # noqa: E402

MESSAGE = ("Why does BookRepository fail against https://api.acme.com/v1/books? "
           "Ask ana@acme.com or ping 10.0.0.12 and internal.acme.net.")
CODE = 'class BookRepository {\n    val base = "https://api.acme.com/v1"\n}\n'
SECRETS = ("api.acme.com", "ana@acme.com", "10.0.0.12", "internal.acme.net", "acme")


class TestValues(unittest.TestCase):
    def test_kinds_in_order(self):
        self.assertEqual(network_values(MESSAGE), [
            ("url", "https://api.acme.com/v1/books"),
            ("email", "ana@acme.com"),
            ("ip", "10.0.0.12"),
            ("host", "internal.acme.net"),
        ])

    def test_url_punctuation_is_trimmed(self):
        self.assertEqual(network_values("see (https://a.com/x), then"),
                         [("url", "https://a.com/x")])

    def test_url_inside_pasted_code_stops_at_the_quote(self):
        text = 'val r = Retrofit.Builder().baseUrl("https://api.acme.com/v1/").build()'
        self.assertEqual(network_values(text), [("url", "https://api.acme.com/v1/")])

    def test_android_namespace_is_exempt(self):
        text = 'xmlns:android="http://schemas.android.com/apk/res/android"'
        self.assertEqual(network_values(text), [])

    def test_host_inside_url_or_email_is_not_repeated(self):
        found = network_values("https://acme.com/a and bo@acme.com")
        self.assertEqual([kind for kind, _ in found], ["url", "email"])

    def test_no_network_values(self):
        self.assertEqual(network_values("rename searchBooks to findBooks"), [])

    def test_mapping_round_trip(self):
        mapping = Mapping()
        self.assertEqual(mapping.ensure_network("url", "https://a.com"), "URL_1")
        self.assertEqual(mapping.ensure_network("url", "https://a.com"), "URL_1")
        self.assertEqual(mapping.ensure_network("host", "b.net"), "HOST_1")
        self.assertTrue(mapping.is_alias("EMAIL_3"))
        loaded = Mapping.from_json(mapping.to_json())
        self.assertEqual(loaded.network, {"https://a.com": "URL_1", "b.net": "HOST_1"})
        self.assertEqual(loaded.ensure_network("url", "https://c.com"), "URL_2")
        self.assertNotIn("network", json.loads(Mapping().to_json()))


class TestSend(BaseApi):
    def test_prompt_with_network_values_is_not_blocked(self):
        preview = preview_turn_api(self.chat, MESSAGE, [Fragment("BookRepository.kt", CODE)])
        self.assertTrue(preview.ok, preview.error)
        sent = "\n".join(m["content"] for m in preview.messages)
        for secret in SECRETS:
            self.assertNotIn(secret, sent)
            self.assertNotIn(secret, preview.system)
        self.assertIn("fail against URL_1? Ask EMAIL_1 or ping IP_1 and HOST_1.", sent)
        self.assertIn("URL_1, EMAIL_1, IP_1 and HOST_1 stand for", preview.system)
        # A preview never changes the chat map.
        self.assertEqual(self.chat.mapping.network, {})

    def test_header_line_only_with_markers(self):
        preview = preview_turn_api(self.chat, "rename it", [Fragment("BookRepository.kt", CODE)])
        self.assertNotIn("HOST_1 stand for", preview.system)

    def test_send_keeps_markers_and_restores_the_answer(self):
        fake = self.provider()
        result = self.send(fake, message=MESSAGE, fragments=[Fragment("BookRepository.kt", CODE)])
        self.assertTrue(result.ok, result.error)
        raw = fake.received[0]["raw"]
        for secret in SECRETS:
            self.assertNotIn(secret, raw)
        stored = json.loads(self.chat_json())["mapping"]["network"]
        self.assertEqual(stored["ana@acme.com"], "EMAIL_1")
        restored = restore_prose("Check URL_1 and write to EMAIL_1.", self.chat.mapping).text
        self.assertEqual(restored,
                         "Check https://api.acme.com/v1/books and write to ana@acme.com.")

    def test_same_value_keeps_its_marker_in_later_turns(self):
        work = copy.deepcopy(self.chat)
        first = preview_turn_api(work, "call internal.acme.net", [])
        self.assertTrue(first.ok, first.error)
        fake = self.provider()
        self.send(fake, message="call internal.acme.net", fragments=[])
        second = preview_turn_api(self.chat, "and internal.acme.net again, plus b.org", [])
        sent = second.messages[-1]["content"]
        self.assertIn("and HOST_1 again, plus HOST_2", sent)


if __name__ == "__main__":
    unittest.main()
