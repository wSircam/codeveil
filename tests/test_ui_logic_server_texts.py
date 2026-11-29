"""Tests of codeveil.ui_logic.server_texts (port of the web serverText)."""

import unittest

from codeveil.ui_logic.server_texts import SERVER_TEXTS, match_server_text


class ServerTextTests(unittest.TestCase):
    def test_known_texts_map_to_key_and_params(self):
        self.assertEqual(match_server_text("2 new, 1 updated, 0 unchanged"),
                         ("server.sendSummary", {"new": 2, "updated": 1, "unchanged": 0}))
        self.assertEqual(match_server_text("leak: original name in the output (alias: C1)"),
                         ("server.leakNameAlias", {"alias": "C1"}))
        self.assertEqual(
            match_server_text("round-trip error: first differing token at position 7 (type name)"),
            ("server.roundtrip", {"position": 7, "type": "name"}))
        self.assertEqual(match_server_text("mentioned in responses 1, 2 and 3"),
                         ("server.mentionedInMany", {"list": "1, 2", "last": 3}))

    def test_unknown_or_empty_text_is_not_matched(self):
        self.assertIsNone(match_server_text("something else"))
        self.assertIsNone(match_server_text(None))
        self.assertIsNone(match_server_text(""))

    def test_every_pattern_names_all_its_groups(self):
        import re

        for pattern, _key, names in SERVER_TEXTS:
            self.assertEqual(re.compile(pattern).groups, len(names), pattern)


if __name__ == "__main__":
    unittest.main()
