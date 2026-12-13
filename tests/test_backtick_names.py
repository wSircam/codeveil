"""Names written with redundant backticks (Kotlin and Swift).

`fooBar` and fooBar are the same name. Restore writes backticks only
around a name that needs them, so the round-trip check must not block a
send because a simple name lost its backticks. Keywords in backticks are
kept as they are. Synthetic names only.
"""

from __future__ import annotations

import unittest

from codeveil import languages
from codeveil.core.obfuscate import Block, InputDoc, obfuscate
from codeveil.core.report import check_roundtrip
from codeveil.core.restore import restore_code
from codeveil.core.textproc import Options

CASES = (
    ("a.kt", "fun `zorblaxIt`(x: Int) = x\nval y = `zorblaxIt`(2)"),
    ("a.kt", "fun `zorblax it`() = 1"),
    ("a.kt", "val `fun` = 1; val `when` = `fun`"),
    ("a.swift", "func f(`zorblax`: Int) -> Int { zorblax }"),
    ("a.swift", 'let `zorblax` = 1; print("\\(`zorblax`)")'),
    ("a.swift", "let `default` = 1; let `self` = 2"),
)


class TestBacktickNames(unittest.TestCase):
    def test_round_trip_and_nothing_travels(self):
        for filename, code in CASES:
            with self.subTest(code=code):
                language = languages.for_file(filename)
                result = obfuscate(InputDoc("", [Block(filename, code)]), Options())
                sent = result.doc.blocks[0].code
                self.assertNotIn("zorblax", sent)
                self.assertIsNone(check_roundtrip(code, sent, result.mapping, language))

    def test_keywords_keep_their_backticks(self):
        code = "val `fun` = 1"
        result = obfuscate(InputDoc("", [Block("a.kt", code)]), Options())
        restored = restore_code(result.doc.blocks[0].code, result.mapping,
                                languages.by_id("kotlin")).text
        self.assertEqual(restored, code)

    def test_a_different_name_still_fails(self):
        result = obfuscate(InputDoc("", [Block("a.kt", "fun `zorblax`() = 1")]), Options())
        self.assertIsNotNone(check_roundtrip(
            "fun `zorblax`() = 1", "fun fn9() = 1", result.mapping, "kotlin"))


if __name__ == "__main__":
    unittest.main()
