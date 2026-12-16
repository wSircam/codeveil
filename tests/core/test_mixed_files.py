"""Mixed files in one send: every block keeps only the names of its own
unit (language + variant), the prose and the leak scan use the union.

Fictional names.
"""

from __future__ import annotations

import tempfile
import unittest

from codeveil import languages
from codeveil.chat.api import preview_turn_api
from codeveil.chat.chats import BlockRecord, ChatStore
from codeveil.chat.turns import Fragment, _build_allowlist, chat_units
from codeveil.core.allowlist import Allowlist
from codeveil.core.mapping import Mapping
from codeveil.core.obfuscate import Block, InputDoc, obfuscate
from codeveil.core.report import MSG_NAME, check_roundtrip, scan_leaks
from codeveil.core.textproc import Options, Report

KOTLIN_CODE = "class Payment(val destination: String) {\n    fun go() = destination\n}"
NAV_XML = (
    '<navigation xmlns:android="http://schemas.android.com/apk/res/android"\n'
    '    xmlns:app="http://schemas.android.com/apk/res-auto">\n'
    '    <action android:id="@+id/to_pay" app:destination="@id/pay" />\n'
    "</navigation>"
)
# A Maven-like file: no Android marker, so the generic XML variant.
POM_XML = '<project>\n  <config Intent="x" Activity="y" />\n</project>'
SWIFT_CODE = "struct Wallet {\n    func open() { setContentView() }\n}"
KOTLIN_GUARD = "class Gate {\n    fun check(guard: Int) = guard\n}"


def _obfuscate(blocks, prompt=""):
    return obfuscate(InputDoc(prompt=prompt, blocks=blocks), Options())


def _chat(home):
    return ChatStore(home).create("t", "goal", [])


class KotlinOnly(unittest.TestCase):
    def test_kotlin_only_keeps_no_xml_names(self):
        result = _obfuscate([Block("Payment.kt", KOTLIN_CODE)])
        self.assertNotIn("destination", result.doc.blocks[0].code)
        with tempfile.TemporaryDirectory() as home:
            fragment = Fragment("Payment.kt", KOTLIN_CODE)
            allowlist = _build_allowlist(_chat(home), Options(), [fragment])
            self.assertEqual(allowlist.units, ("kotlin",))
            self.assertFalse(allowlist.keeps("destination"))
            preview = preview_turn_api(_chat(home), "review", [fragment])
            self.assertTrue(preview.ok, preview.report.errors)
            self.assertNotIn("destination", preview.text)


class KotlinAndAndroidXml(unittest.TestCase):
    def setUp(self):
        self.result = _obfuscate(
            [Block("Payment.kt", KOTLIN_CODE), Block("nav_graph.xml", NAV_XML)],
            prompt="fix the destination, see destination() and `destination`",
        )
        self.kotlin, self.xml = self.result.doc.blocks

    def test_name_aliased_in_kotlin_and_plain_in_the_xml_attribute(self):
        alias = self.result.mapping.alias_of("destination")
        self.assertIsNotNone(alias)
        self.assertNotIn("destination", self.kotlin.code)
        self.assertIn(alias, self.kotlin.code)
        self.assertIn("app:destination=", self.xml.code)
        self.assertEqual(self.result.report.errors, [])

    def test_variants_are_resolved_and_carried(self):
        self.assertEqual(self.kotlin.variant, "")
        self.assertEqual(self.xml.variant, "android")

    def test_roundtrip_per_block(self):
        self.assertIsNone(check_roundtrip(
            KOTLIN_CODE, self.kotlin.code, self.result.mapping, languages.by_id("kotlin")))
        self.assertIsNone(check_roundtrip(
            NAV_XML, self.xml.code, self.result.mapping, languages.by_id("xml")))

    def test_prose_word_kept_by_one_unit_only_follows_the_alias_rule(self):
        # D2: `destination` has an alias (Kotlin) and only the Android XML
        # keeps it: a plain lowercase word stays (warning), a call or a
        # backticked word takes the alias.
        alias = self.result.mapping.alias_of("destination")
        prompt = self.result.doc.prompt
        self.assertIn("fix the destination,", prompt)
        self.assertIn("see %s()" % alias, prompt)
        self.assertIn("`%s`" % alias, prompt)
        self.assertIn("destination", self.result.report.plain_words_matching)

    def test_word_kept_by_every_unit_stays_plain(self):
        result = _obfuscate(
            [Block("Payment.kt", KOTLIN_CODE), Block("nav_graph.xml", NAV_XML)],
            prompt="the Intent opens it",
        )
        self.assertIn("the Intent opens", result.doc.prompt)


class SwiftAndKotlin(unittest.TestCase):
    def test_each_block_keeps_only_its_own_lists(self):
        result = _obfuscate([Block("Gate.kt", KOTLIN_GUARD), Block("Wallet.swift", SWIFT_CODE)])
        kotlin, swift = result.doc.blocks
        # guard is a Swift keyword, not a Kotlin name.
        self.assertNotIn("guard", kotlin.code)
        # setContentView is an Android name, not a Swift one.
        self.assertNotIn("setContentView", swift.code)
        self.assertIn("struct", swift.code)
        self.assertIn("class", kotlin.code)
        self.assertEqual(result.report.errors, [])


class GenericXml(unittest.TestCase):
    def test_generic_xml_does_not_keep_android_names(self):
        result = _obfuscate([Block("pom.xml", POM_XML)])
        block = result.doc.blocks[0]
        self.assertEqual(block.variant, "")
        self.assertNotIn("Intent", block.code)
        self.assertNotIn("Activity", block.code)

    def test_android_variant_chosen_by_hand_keeps_them(self):
        result = _obfuscate([Block("pom.xml", POM_XML, "android")])
        block = result.doc.blocks[0]
        self.assertEqual(block.variant, "android")
        self.assertIn("Intent=", block.code)
        self.assertIn("Activity=", block.code)

    def test_unknown_variant_rejects_the_block(self):
        result = _obfuscate([Block("pom.xml", POM_XML, "maven"), Block("A.kt", "class A")])
        self.assertEqual(len(result.doc.blocks), 1)
        self.assertEqual(result.report.errors, [languages.unsupported_variant_message(
            "pom.xml", "maven")])

    def test_kotlin_has_no_variants(self):
        result = _obfuscate([Block("A.kt", "class A", "android")])
        self.assertEqual(result.doc.blocks, [])
        self.assertTrue(result.report.errors)


class PerBlockLeakScan(unittest.TestCase):
    """A name kept by one block's lists must not survive in a block whose
    own allowlist does not keep it."""

    def _scan(self, block_allowlists):
        original = InputDoc(prompt="", blocks=[
            Block("Payment.kt", KOTLIN_CODE), Block("nav_graph.xml", NAV_XML, "android")])
        leaked = InputDoc(prompt="", blocks=[
            Block("Cls1.kt", "class Cls1(val destination: String)"),
            Block("res_navigation_1.xml", "<navigation />", "android")])
        union = Allowlist.load_default(active_units=("kotlin", "xml/android"))
        per_block = [union.for_unit("kotlin"), union.for_unit("xml", "android")]
        report = Report()
        scan_leaks(original, leaked, Mapping(), union, report, None,
                   per_block if block_allowlists else None)
        return report

    def test_leak_in_the_block_that_does_not_keep_it(self):
        report = self._scan(True)
        self.assertIn(MSG_NAME, report.errors)
        self.assertTrue(any(item.startswith("name:") for item in report.findings))

    def test_union_alone_does_not_see_it(self):
        self.assertEqual(self._scan(False).errors, [])


class ChatUnits(unittest.TestCase):
    def test_units_sorted_and_deduplicated(self):
        with tempfile.TemporaryDirectory() as home:
            chat = _chat(home)
            chat.blocks.append(BlockRecord("b1", "nav_graph.xml", variant="android"))
            chat.blocks.append(BlockRecord("b2", "Wallet.swift"))
            chat.blocks.append(BlockRecord("b3", "Old.java", deleted=True))
            fragments = [Fragment("Payment.kt", KOTLIN_CODE), Fragment("pom.xml", POM_XML)]
            self.assertEqual(chat_units(chat, fragments),
                             ["kotlin", "swift", "xml", "xml/android"])

    def test_a_new_version_replaces_the_stored_variant(self):
        with tempfile.TemporaryDirectory() as home:
            chat = _chat(home)
            chat.blocks.append(BlockRecord("b1", "nav_graph.xml", variant="android"))
            fragment = Fragment("nav_graph.xml", NAV_XML, variant="")
            self.assertEqual(chat_units(chat, [fragment]), ["xml"])

    def test_no_blocks_no_language_lists(self):
        with tempfile.TemporaryDirectory() as home:
            allowlist = _build_allowlist(_chat(home), Options())
            self.assertEqual(allowlist.units, ())
            self.assertFalse(allowlist.keeps("String"))
            self.assertTrue(allowlist.keeps("data"))


class PerUnitAllowlist(unittest.TestCase):
    def setUp(self):
        self.base = Allowlist.load_default()

    def test_variant_lists_are_added_to_the_language_lists(self):
        generic = self.base.for_unit("xml")
        android = self.base.for_unit("xml", "android")
        for name in ("xmlns", "encoding"):
            self.assertTrue(generic.keeps(name), name)
            self.assertTrue(android.keeps(name), name)
        for name in ("orientation", "layout_width", "TextView"):
            self.assertFalse(generic.keeps(name), name)
            self.assertTrue(android.keeps(name), name)

    def test_variant_package_prefixes(self):
        self.assertFalse(self.base.for_unit("xml").keeps_package("androidx.core.View"))
        self.assertTrue(self.base.for_unit("xml", "android").keeps_package("androidx.core.View"))

    def test_for_unit_keeps_the_extras(self):
        extended = self.base.with_units(("kotlin", "swift")).with_extra("plugin", ["zzOnly"])
        self.assertTrue(extended.for_unit("swift").keeps("zzOnly"))
        self.assertEqual(extended.for_unit("swift").units, ("swift",))

    def test_keeps_everywhere(self):
        union = self.base.with_units(("kotlin", "xml/android"))
        self.assertTrue(union.keeps("destination"))
        self.assertFalse(union.keeps_everywhere("destination"))
        self.assertTrue(union.keeps_everywhere("Intent"))
        self.assertTrue(union.keeps_everywhere("data"))
        self.assertTrue(union.keeps_everywhere("NEW_thing"))
        self.assertTrue(self.base.for_unit("xml", "android").keeps_everywhere("destination"))


if __name__ == "__main__":
    unittest.main()
