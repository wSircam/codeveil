"""Language of each AI code block (response.block_language): the layered
rule (user choice, tag, file name, single chat language, lexer trial,
plain text) and the display variant.

Fictional domain: a shopping cart.
"""

from __future__ import annotations

import unittest

from codeveil.chat.response import (
    BlockContext,
    block_language,
    restore_response,
    valid_choice,
)
from codeveil.core.obfuscate import Block, InputDoc, obfuscate
from codeveil.core.textproc import Options

KOTLIN = (
    "package com.shop.cart\n\n"
    "class CartRepository(private val api: CartService) {\n"
    "    fun loadItems(owner: String): List<CartItem> {\n"
    '        return api.fetchItems("cart/" + owner)\n'
    "    }\n"
    "}"
)
LAYOUT = (
    '<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"\n'
    '    android:layout_width="match_parent">\n'
    '    <TextView android:id="@+id/cart_title" android:text="@string/cart_heading" />\n'
    "</LinearLayout>"
)
MIXED = ("kotlin", "xml/android")


def obfuscated():
    """(mapping, obfuscated Kotlin, obfuscated layout, layout alias name)."""
    result = obfuscate(InputDoc("review", [Block("CartRepository.kt", KOTLIN),
                                           Block("activity_cart.xml", LAYOUT)]), Options())
    kotlin, layout = result.doc.blocks
    return result.mapping, kotlin.code, layout.code, layout.filename


class TestLayers(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.mapping, cls.kotlin, cls.layout, cls.layout_name = obfuscated()

    def pick(self, lang="", name="", code="", context=None, index=1, real_name=""):
        result = block_language(lang, name, context, code, index, self.mapping, real_name)
        return result.language, result.variant, result.source, result.variant_auto

    def test_tag(self):
        self.assertEqual(self.pick("swift", context=BlockContext(("kotlin",))),
                         ("swift", "", "tag", False))
        self.assertEqual(self.pick("kotlin", "Cls1.swift"), ("kotlin", "", "tag", False))

    def test_file_name(self):
        self.assertEqual(self.pick("", "Cls1.kt"), ("kotlin", "", "name", False))
        self.assertEqual(self.pick("text", "Cls1.swift", context=BlockContext(("kotlin",))),
                         ("swift", "", "name", False))

    def test_single_language(self):
        self.assertEqual(self.pick(code="x", context=BlockContext(("kotlin",))),
                         ("kotlin", "", "single", False))
        # Variants share their language: still one language.
        self.assertEqual(self.pick(code="<a/>", context=BlockContext(("xml", "xml/android")))[2],
                         "single")

    def test_lexer_winner(self):
        context = BlockContext(MIXED)
        self.assertEqual(self.pick(code=self.kotlin, context=context),
                         ("kotlin", "", "lexer", False))
        self.assertEqual(self.pick(code=self.layout, context=context),
                         ("xml", "android", "lexer", True))
        restored = block_language("", "", context, self.kotlin, 1, self.mapping).restored
        self.assertIn("CartRepository", restored.text)

    def test_lexer_tie_is_plain_text(self):
        # Valid Kotlin and valid XML text, both restore the same aliases.
        self.assertEqual(self.pick(code="prop1.fn2(prop2)", context=BlockContext(MIXED)),
                         ("", "", "none", False))

    def test_no_clean_candidate_is_plain_text(self):
        self.assertEqual(self.pick(code="val x = Cls1(<\n", context=BlockContext(MIXED)),
                         ("", "", "none", False))

    def test_no_known_alias_is_plain_text(self):
        self.assertEqual(self.pick(code="val x = 1", context=BlockContext(("kotlin", "swift"))),
                         ("", "", "none", False))

    def test_without_context_only_tag_and_name(self):
        self.assertEqual(self.pick(code=self.kotlin), ("", "", "none", False))

    def test_user_choice_wins(self):
        context = BlockContext(MIXED, choices={"1": {"language": "swift", "variant": ""}})
        self.assertEqual(self.pick("kotlin", "Cls1.kt", context=context),
                         ("swift", "", "user", False))
        plain = BlockContext(MIXED, choices={"1": {"language": "", "variant": ""}})
        self.assertEqual(self.pick("kotlin", context=plain), ("", "", "user", False))
        # Another segment's choice does not apply.
        self.assertEqual(self.pick("kotlin", context=context, index=3)[2], "tag")

    def test_invalid_stored_choice_is_ignored(self):
        for stored in ({"language": "cobol", "variant": ""},
                       {"language": "xml", "variant": "maven"},
                       {"language": "", "variant": "android"},
                       "kotlin", None):
            with self.subTest(stored=stored):
                context = BlockContext(MIXED, choices={"1": stored})
                self.assertEqual(self.pick("kotlin", context=context)[2], "tag")

    def test_valid_choice(self):
        self.assertTrue(valid_choice("", ""))
        self.assertTrue(valid_choice("xml", "android"))
        self.assertTrue(valid_choice("kotlin", ""))
        for language, variant in (("", "android"), ("kotlin", "android"), ("KOTLIN", ""),
                                  ("xml", "auto"), (None, ""), ("kotlin", None)):
            self.assertFalse(valid_choice(language, variant), (language, variant))


class TestVariant(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.mapping, cls.kotlin, cls.layout, cls.layout_name = obfuscated()

    def variant(self, context=None, real_name="", code=None):
        result = block_language("xml", self.layout_name, context,
                                self.layout if code is None else code, 1, self.mapping,
                                real_name)
        return result.variant, result.variant_auto

    def test_from_markers(self):
        self.assertEqual(self.variant(), ("android", True))
        self.assertEqual(self.variant(code="<project><version>1</version></project>"), ("", False))

    def test_from_the_matching_chat_block(self):
        stored_generic = BlockContext(("xml",), {"activity_cart.xml": ""})
        self.assertEqual(self.variant(stored_generic, "activity_cart.xml"), ("", False))
        stored_android = BlockContext(("xml/android",), {"activity_cart.xml": "android"})
        self.assertEqual(self.variant(stored_android, "activity_cart.xml"), ("android", False))
        # Another file of the chat does not decide.
        self.assertEqual(self.variant(stored_generic, "other.xml"), ("android", True))

    def test_restore_response_fills_the_segment_fields(self):
        text = ("Here:\n\n```\n%s\n```\n\nFile: %s\n```xml\n%s\n```"
                % (self.kotlin, self.layout_name, self.layout))
        context = BlockContext(MIXED, {"activity_cart.xml": "android"})
        restored = restore_response(text, self.mapping, context)
        code = [segment for segment in restored["segments"] if segment["type"] == "code"]
        self.assertEqual([(s["language"], s["variant"], s["source"], s["variant_auto"])
                          for s in code],
                         [("kotlin", "", "lexer", False), ("xml", "android", "tag", False)])
        self.assertEqual(code[1]["name"], "activity_cart.xml")
        self.assertIn("CartRepository", code[0]["code"])
        self.assertIn("@+id/cart_title", code[1]["code"])
        self.assertEqual(code[0]["lang"], "")
        # Without context (live streaming) the untagged block is plain text.
        live = restore_response(text, self.mapping)["segments"][1]
        self.assertEqual((live["language"], live["source"]), ("", "none"))
        self.assertIn("CartRepository", live["code"])


if __name__ == "__main__":
    unittest.main()
