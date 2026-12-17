"""Tests for the Android XML lexer.

Fictional fixtures: a pet shop (tests/fixtures/android).
"""

from __future__ import annotations

import os
import random
import unittest

from codeveil import languages
from codeveil.languages.xml.lexer import TOKEN_CDATA, TOKEN_DECL, TOKEN_TEXT, tokenize
from repo_paths import TESTS_DIR

ANDROID_DIR = os.path.join(TESTS_DIR, "fixtures", "android")
PIECES = (
    "<", ">", "/", "/>", "</", "=", '"', "'", "<!--", "-->", "<![CDATA[", "]]>",
    "<?xml", "?>", "<!DOCTYPE", "[", "]", ":", ".", "-", "_", " ", "\n", "\t",
    "TextView", "android:text", "app:x", "@+id/tv_a", "?attr/y", "&amp;", "Hello",
    "16dp", "#FF0000", "\u00f1", "\x00", "\r\n", "STR_1", "res_id_1", "NEW_x",
)


def _types(text):
    return [(token.type, token.text) for token in tokenize(text)]


class Lossless(unittest.TestCase):
    def test_fixtures(self):
        for name in sorted(os.listdir(ANDROID_DIR)):
            if not name.endswith(".xml"):
                continue
            with open(os.path.join(ANDROID_DIR, name), encoding="utf-8") as handle:
                text = handle.read()
            self.assertEqual("".join(t.text for t in tokenize(text)), text, name)

    def test_200_random_inputs(self):
        rng = random.Random(20261120)
        for _ in range(200):
            text = "".join(rng.choice(PIECES) for _ in range(rng.randint(0, 60)))
            tokens = tokenize(text)
            self.assertEqual("".join(t.text for t in tokens), text)
            self.assertTrue(all(t.text for t in tokens))

    def test_unterminated_runs_to_the_end(self):
        for text in ('<a b="unclosed', "<!-- unclosed", "<![CDATA[ x", "<?xml v", "<!DOCTYPE [ x"):
            tokens = tokenize(text)
            self.assertEqual("".join(t.text for t in tokens), text)
        self.assertEqual(tokenize("<!-- x")[0].type, "COMMENT")
        self.assertEqual(tokenize("<![CDATA[ x")[0].type, TOKEN_CDATA)


class Types(unittest.TestCase):
    def test_tag_with_attributes(self):
        self.assertEqual(
            _types('<TextView android:text="Hello" app:x=\'1\'/>'),
            [
                ("PUNCT", "<"), ("IDENT", "TextView"), ("WS", " "),
                ("IDENT", "android:text"), ("PUNCT", "="), ("STRING", '"Hello"'),
                ("WS", " "), ("IDENT", "app:x"), ("PUNCT", "="), ("STRING", "'1'"),
                ("PUNCT", "/"), ("PUNCT", ">"),
            ],
        )

    def test_class_with_package_is_an_ident(self):
        tokens = tokenize("<com.petland.ui.PetCard/>")
        self.assertEqual(tokens[1].text, "com.petland.ui.PetCard")
        self.assertEqual(tokens[1].type, "IDENT")

    def test_text_comment_cdata_and_declaration(self):
        types = _types('<?xml version="1.0"?>\n<!-- note -->\n<a>  Tom &amp; Jerry <![CDATA[x<y]]></a>')
        self.assertIn((TOKEN_DECL, '<?xml version="1.0"?>'), types)
        self.assertIn(("COMMENT", "<!-- note -->"), types)
        self.assertIn((TOKEN_TEXT, "Tom &amp; Jerry"), types)
        self.assertIn((TOKEN_CDATA, "<![CDATA[x<y]]>"), types)
        self.assertIn(("WS", "  "), types)

    def test_doctype_with_subset(self):
        first = tokenize('<!DOCTYPE a [ <!ENTITY x "y>z"> ]><a/>')[0]
        self.assertEqual(first.type, TOKEN_DECL)
        self.assertEqual(first.text, '<!DOCTYPE a [ <!ENTITY x "y>z"> ]>')

    def test_loose_less_than_is_punctuation(self):
        self.assertEqual(
            _types("a < b"),
            [(TOKEN_TEXT, "a"), ("WS", " "), ("PUNCT", "<"), ("WS", " "), (TOKEN_TEXT, "b")],
        )


class Registry(unittest.TestCase):
    def test_extension_and_fence_tag(self):
        self.assertEqual(languages.by_filename("activity_cart.xml").id, "xml")
        self.assertEqual(languages.by_filename("AndroidManifest.XML").id, "xml")
        self.assertEqual(languages.by_fence_tag("xml").id, "xml")
        xml = [item for item in languages.for_config() if item["id"] == "xml"]
        self.assertEqual(xml[0]["extensions"], [".xml"])


if __name__ == "__main__":
    unittest.main()
