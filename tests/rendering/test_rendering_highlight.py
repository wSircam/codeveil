"""Syntax highlighting ranges (rendering.highlight)."""

import unittest

from codeveil.rendering.highlight import MAX_HIGHLIGHT_CHARS, highlight


def kinds(code, language):
    return [(code[s:s + n], k) for s, n, k in highlight(code, language)]


class HighlightTest(unittest.TestCase):
    def test_kotlin_kinds(self):
        code = ('@Inject class Foo(val x: Int) { /* a\nb */\n'
                '  fun bar() = baz("s", 3) + NEW_q\n}')
        found = kinds(code, "kotlin")
        for expected in (("Inject", "annotation"), ("class", "keyword"), ("Foo", "type"),
                         ("val", "keyword"), ("/* a\nb */", "comment"), ("bar", "function"),
                         ('"s"', "string"), ("3", "number"), ("NEW_q", "new")):
            self.assertIn(expected, found)
        self.assertNotIn(("x", "keyword"), found)

    def test_ranges_cover_the_original_text(self):
        code = 'val s = "x"\n// c\n'
        for start, length, _kind in highlight(code, "kotlin"):
            self.assertTrue(0 <= start and start + length <= len(code))

    def test_no_language_or_too_long_gives_nothing(self):
        self.assertEqual(highlight("class A", ""), [])
        self.assertEqual(highlight("class A", "cobol"), [])
        self.assertEqual(highlight("a" * (MAX_HIGHLIGHT_CHARS + 1), "kotlin"), [])

    def test_xml_names_and_values(self):
        found = kinds('<a android:id="@+id/x"/>', "xml")
        self.assertIn(("android:id", "keyword"), found)
        self.assertIn(('"@+id/x"', "string"), found)


if __name__ == "__main__":
    unittest.main()
