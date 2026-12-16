"""Tests for Android XML and R.<type>.<name>.

Fictional fixtures of a pet shop (tests/fixtures/android). CODEVEIL_HOME
points to an empty temporary folder: all the view access plugins are
active.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from unittest import mock

from codeveil import languages
from codeveil.chat.api import preview_turn_api
from codeveil.chat.turns import Fragment
from codeveil.chat.chats import ChatStore, Turn
from codeveil.core.mapping import Mapping
from codeveil.core.obfuscate import Block, InputDoc, obfuscate
from codeveil.core.report import check_roundtrip, network_findings
from codeveil.chat.response import new_in_responses, restore_response
from codeveil.core.restore import restore_code, restore_filename
from codeveil.core.textproc import Options
from repo_paths import TESTS_DIR

ANDROID_DIR = os.path.join(TESTS_DIR, "fixtures", "android")
XML = languages.by_id("xml")
KOTLIN = languages.by_id("kotlin")
# Real names of the fixtures that must never come out.
REAL_NAMES = (
    "tv_pet_name", "tv_stock_notice", "pet_card", "btn_pay",
    "cart_title", "shop_purple", "button_background", "borderColor",
    "PetCard", "petland", "cart", "CartActivity", "onPayClicked",
    "activity_cart", "fragment_detail", "tvPetName", "tvStockNotice",
    "ActivityCartBinding", "DetailFragment", "Petland", "Few", "Photo",
    "Pay", "pets", "card_margin",
)
_ENV = {}


def setUpModule():
    _ENV["dir"] = tempfile.TemporaryDirectory()
    _ENV["patch"] = mock.patch.dict(os.environ, {"CODEVEIL_HOME": _ENV["dir"].name})
    _ENV["patch"].start()


def tearDownModule():
    _ENV["patch"].stop()
    _ENV["dir"].cleanup()


def _read(name):
    with open(os.path.join(ANDROID_DIR, name), encoding="utf-8") as handle:
        return handle.read()


def _obfuscate(names, prompt="", mapping=None):
    blocks = [Block(name, _read(name)) for name in names]
    return obfuscate(InputDoc(prompt=prompt, blocks=blocks), Options(), mapping=mapping)


def _everything(result):
    return "\n".join([result.doc.prompt] + [b.filename + "\n" + b.code for b in result.doc.blocks])


def _alias_id(code):
    return re.search(r'android:id="@\+id/(res_id_\d+)"', code).group(1)


class Layout(unittest.TestCase):
    def setUp(self):
        self.res = _obfuscate(["activity_cart.xml"])
        self.xml = self.res.doc.blocks[0].code

    def test_no_errors_or_leaks(self):
        self.assertEqual(self.res.report.errors, [])
        output = _everything(self.res)
        for real in REAL_NAMES:
            self.assertIsNone(re.search(r"\b%s\b" % re.escape(real), output), real)

    def test_technical_values_are_kept(self):
        for text in (
            "<androidx.constraintlayout.widget.ConstraintLayout", "<TextView", "<Button",
            'android:layout_width="match_parent"', 'android:padding="16dp"',
            'android:textSize="18sp"', 'android:visibility="gone"',
            'app:layout_constraintTop_toTopOf="parent"',
            'style="@style/Widget.MaterialComponents.Button.OutlinedButton"',
            'xmlns:android="http://schemas.android.com/apk/res/android"',
            'xmlns:tools="http://schemas.android.com/tools"',
            '<?xml version="1.0" encoding="utf-8"?>',
        ):
            self.assertIn(text, self.xml)

    def test_project_names_are_obfuscated(self):
        self.assertRegex(self.xml, r'android:id="@\+id/res_id_\d+"')
        self.assertRegex(self.xml, r'android:text="@string/res_string_\d+"')
        self.assertRegex(self.xml, r'android:text="STR_\d+"')
        self.assertRegex(self.xml, r'tools:context="\.pkg\d+\.Cls\d+"')
        self.assertRegex(self.xml, r"<com\.pkg\d+\.pkg\d+\.Cls\d+")
        self.assertRegex(self.xml, r'app:res_attr_\d+="@color/res_color_\d+"')
        self.assertRegex(self.xml, r'android:onClick="fn\d+"')
        self.assertNotIn("Cart screen", self.xml)
        self.assertRegex(self.xml, r"<!--@ai the Cls\d+ shows")

    def test_file_name_and_restoration(self):
        name = self.res.doc.blocks[0].filename
        self.assertRegex(name, r"^res_layout_\d+\.xml$")
        self.assertEqual(restore_filename(name, self.res.mapping), "activity_cart.xml")

    def test_round_trip(self):
        original = _read("activity_cart.xml")
        self.assertIsNone(check_roundtrip(original, self.xml, self.res.mapping, XML))
        self.assertIsNone(check_roundtrip(original, self.xml, self.res.mapping, "xml"))
        restored = restore_code(self.xml, self.res.mapping, XML)
        self.assertIn('android:id="@+id/tv_pet_name"', restored.text)
        self.assertIn('android:text="Few units left"', restored.text)
        self.assertEqual(restored.unknown_aliases, [])


class Values(unittest.TestCase):
    def test_strings_and_styles(self):
        res = _obfuscate(["strings.xml", "CartActivity.kt"])
        xml, kotlin = res.doc.blocks[0].code, res.doc.blocks[1].code
        self.assertEqual(res.doc.blocks[0].filename, "strings.xml")
        self.assertRegex(xml, r'<style name="res_style_\d+" parent="Theme.MaterialComponents.DayNight.NoActionBar">')
        self.assertIn('<item name="colorPrimary">@color/', xml)
        self.assertIn('<item name="android:windowBackground">@drawable/', xml)
        alias = re.search(r'<string name="(res_string_\d+)">STR_\d+</string>', xml).group(1)
        self.assertIn("R.string.%s" % alias, kotlin)
        self.assertEqual(res.report.errors, [])
        original = _read("strings.xml")
        self.assertIsNone(check_roundtrip(original, xml, res.mapping, XML))
        self.assertEqual(restore_code(xml, res.mapping, XML).text.strip(), original.strip())

    def test_dotted_style_and_r_style(self):
        mapping = Mapping()
        xml = '<resources><style name="Theme.Petland.Dark"/></resources>'
        kotlin = "fun f() { setTheme(R.style.Theme_Petland_Dark) }"
        res = obfuscate(InputDoc("", [Block("skins.xml", xml), Block("A.kt", kotlin)]), Options(), mapping)
        alias = re.search(r'name="(res_style_\d+)"', res.doc.blocks[0].code).group(1)
        self.assertIn("R.style.%s)" % alias, res.doc.blocks[1].code)
        self.assertIn("Theme.Petland.Dark", restore_code(res.doc.blocks[0].code, mapping, XML).text)
        self.assertIn("R.style.Theme_Petland_Dark", restore_code(res.doc.blocks[1].code, mapping, KOTLIN).text)


class Consistency(unittest.TestCase):
    def test_mixed_submission(self):
        res = _obfuscate(
            ["CartActivity.kt", "DetailFragment.kt", "activity_cart.xml", "strings.xml"],
            prompt="make tv_pet_name and tvStockNotice show up in ActivityCartBinding",
        )
        activity, fragment, xml = (b.code for b in res.doc.blocks[:3])
        self.assertEqual(res.report.errors, [])
        name_id = _alias_id(xml)
        number = name_id.rsplit("_", 1)[1]
        self.assertIn("binding.resId%s.text" % number, activity)
        self.assertIn("R.id.%s)" % name_id, fragment)
        layout = res.doc.blocks[2].filename[:-4]
        self.assertIn("ResLayout%sBinding" % layout.rsplit("_", 1)[1], activity)
        self.assertIn("R.layout.res_layout_", fragment)
        class_alias = re.search(r'tools:context="\.pkg\d+\.(Cls\d+)"', xml).group(1)
        self.assertIn("class %s :" % class_alias, activity)
        method = re.search(r'android:onClick="(fn\d+)"', xml).group(1)
        self.assertIn("fun %s(" % method, activity)
        self.assertIn(name_id, res.doc.prompt)
        self.assertIn("ResLayout%sBinding" % layout.rsplit("_", 1)[1], res.doc.prompt)
        for real in REAL_NAMES:
            self.assertIsNone(re.search(r"\b%s\b" % re.escape(real), _everything(res)), real)
        names = ["CartActivity.kt", "DetailFragment.kt", "activity_cart.xml", "strings.xml"]
        for name, block in zip(names, res.doc.blocks):
            language = languages.for_file(name)
            self.assertIsNone(check_roundtrip(_read(name), block.code, res.mapping, language), name)

    def test_chat_preview(self):
        with tempfile.TemporaryDirectory() as home:
            chat = ChatStore(home).create("cart", "show notices", [])
            fragments = [Fragment(n, _read(n)) for n in ("activity_cart.xml", "CartActivity.kt")]
            preview = preview_turn_api(chat, "make tv_stock_notice show up", fragments)
        self.assertTrue(preview.ok, preview.error)
        self.assertIn("res_layout_1.xml", preview.text)
        self.assertNotIn("tv_stock_notice", preview.text)
        self.assertIn("http://schemas.android.com/apk/res/android", preview.text)

    def test_two_submissions_of_the_same_chat(self):
        first = _obfuscate(["activity_cart.xml"])
        mapping = Mapping.from_json(first.mapping.to_json())
        second = _obfuscate(["DetailFragment.kt", "CartActivity.kt"], mapping=mapping)
        name_id = _alias_id(first.doc.blocks[0].code)
        self.assertIn("R.id.%s)" % name_id, second.doc.blocks[0].code)
        self.assertIn(".resId%s." % name_id.rsplit("_", 1)[1], second.doc.blocks[1].code)

    def test_kotlin_first_and_xml_after(self):
        mapping = Mapping()
        kotlin = obfuscate(InputDoc("", [Block("A.kt", "fun f() { binding.tvPetName.text = x }")]),
                           Options(), mapping)
        self.assertIn("binding.resId1.", kotlin.doc.blocks[0].code)
        xml = obfuscate(InputDoc("", [Block("a.xml", '<TextView android:id="@+id/tv_pet_name"/>')]),
                        Options(), mapping)
        self.assertIn("@+id/res_id_1", xml.doc.blocks[0].code)

    def test_framework_and_library_r(self):
        kotlin = (
            "fun f() {\n    a(android.R.id.home)\n"
            "    b(com.google.android.material.R.style.Widget_Material3_Button)\n"
            "    c(R.style.Theme_MaterialComponents_DayNight)\n    d(R.id.NEW_tv_notice)\n}"
        )
        res = obfuscate(InputDoc("", [Block("A.kt", kotlin)]), Options())
        code = res.doc.blocks[0].code
        for text in ("android.R.id.home", ".R.style.Widget_Material3_Button",
                     "R.style.Theme_MaterialComponents_DayNight", "R.id.NEW_tv_notice"):
            self.assertIn(text, code)
        self.assertEqual(res.report.errors, [])


class Answer(unittest.TestCase):
    def test_xml_block_and_new_names(self):
        res = _obfuscate(["activity_cart.xml", "CartActivity.kt"])
        name_id = _alias_id(res.doc.blocks[0].code)
        text = (
            "Change in the layout:\n```xml\n<TextView android:id=\"@+id/NEW_tv_notice\""
            " app:layout_constraintTop_toBottomOf=\"@id/%s\" android:text=\"STR_1\"/>\n```\n"
            "```kotlin\nbinding.NEWTvNotice.visibility = View.GONE\nval x = R.id.NEW_tv_notice\n```"
        ) % name_id
        restored = restore_response(text, res.mapping)
        xml, kotlin = (s["code"] for s in restored["segments"] if s["type"] == "code")
        self.assertIn('@+id/NEW_tv_notice" app:layout_constraintTop_toBottomOf="@id/tv_pet_name"', xml)
        self.assertIn('android:text="Few units left"', xml)
        self.assertIn("binding.NEWTvNotice.visibility", kotlin)
        self.assertIn("R.id.NEW_tv_notice", kotlin)
        self.assertIn("NEW_tv_notice", restored["new_names"])
        self.assertIn("NEWTvNotice", restored["new_names"])
        with tempfile.TemporaryDirectory() as home:
            chat = ChatStore(home).create("cart", "notices", [])
            chat.mapping = res.mapping
            chat.turns.append(Turn(n=1, role="response", text=text, at="2026-11-20T12:00:00"))
            self.assertIn("NEW_tv_notice", new_in_responses(chat))

    def test_unknown_aliases(self):
        res = _obfuscate(["activity_cart.xml"])
        kotlin = restore_code("x(R.id.res_id_99, binding.resId98)", res.mapping, KOTLIN)
        self.assertEqual(kotlin.unknown_aliases, ["res_id_99", "resId98"])
        xml = restore_code('<a b="@id/res_id_97"/>', res.mapping, XML)
        self.assertEqual(xml.unknown_aliases, ["res_id_97"])
        incomplete = restore_code("<a>\n    <!-- rest unchanged -->\n</a>", res.mapping, XML)
        self.assertEqual(incomplete.warnings,
                         ["incomplete code (line 2): omitted code comment"])


class Leaks(unittest.TestCase):
    def test_namespace_urls_are_exempt(self):
        self.assertEqual(network_findings('a="http://schemas.android.com/apk/res/android"'), [])
        self.assertEqual(network_findings('"http://schemas.android.com/apk/res-auto" and '
                                          '"http://schemas.android.com/tools"'), [])
        self.assertNotEqual(network_findings('"http://schemas.android.com/toolsx"'), [])
        self.assertNotEqual(network_findings('"http://schemas.android.com/apk/res/com.shop"'), [])
        self.assertNotEqual(network_findings('"https://shop.example.org/x"'), [])

    def test_own_url_in_xml(self):
        xml = ('<a xmlns:p="http://schemas.android.com/apk/res/com.petland">\n'
               '<!--@ai see https://petland.example.com -->\n</a>')
        res = obfuscate(InputDoc("", [Block("a.xml", xml)]), Options())
        self.assertNotIn("petland", res.doc.blocks[0].code.split("<!--")[0])
        self.assertNotIn("leak: URL in the output", res.report.errors)
        self.assertIn("<!--@ai see URL_1 -->", res.doc.blocks[0].code)


class MapJson(unittest.TestCase):
    def test_json_without_resources_does_not_change(self):
        res = obfuscate(InputDoc("", [Block("A.kt", "class Book { val bookTitle = 1 }")]), Options())
        self.assertNotIn("resources", json.loads(res.mapping.to_json()))

    def test_json_with_resources(self):
        res = _obfuscate(["strings.xml"])
        data = json.loads(res.mapping.to_json())
        self.assertIn("res_style_1", data["res_forms"])
        copy = Mapping.from_json(res.mapping.to_json())
        self.assertEqual(copy.resource_alias("style", "Theme.Petland"), "res_style_1")
        self.assertEqual(copy.ensure_resource("string", "new_text"), "res_string_3")
        self.assertIn("res_string", res.report.counts)
        self.assertTrue(copy.is_alias("res_id_4"))
        self.assertFalse(copy.is_alias("res_foo_4"))


if __name__ == "__main__":
    unittest.main()
