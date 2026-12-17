"""Tests for the view access plugins.

View Binding and findViewById, the plugin registry and the `view_access`
key (formerly `acceso_vistas`) of config.json. Fictional domain: a pet
shop.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from unittest import mock

from codeveil import languages
from codeveil.android import view_access
from codeveil.android.view_access import view_binding as vb
from codeveil.core.mapping import Mapping
from codeveil.core.obfuscate import Block, InputDoc, obfuscate
from codeveil.core.report import check_roundtrip
from codeveil.core.restore import restore_code, restore_prose
from codeveil.core.textproc import Options
from repo_paths import TESTS_DIR

ANDROID_DIR = os.path.join(TESTS_DIR, "fixtures", "android")
KOTLIN = languages.by_id("kotlin")


def _read(name):
    with open(os.path.join(ANDROID_DIR, name), encoding="utf-8") as handle:
        return handle.read()


def _obfuscate(blocks, prompt="", mapping=None):
    return obfuscate(InputDoc(prompt=prompt, blocks=blocks), Options(), mapping=mapping)


class _WithHome(unittest.TestCase):
    """Temporary CODEVEIL_HOME with an optional config.json."""

    config = None

    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        if self.config is not None:
            with open(os.path.join(self.home.name, "config.json"), "w", encoding="utf-8") as handle:
                json.dump(self.config, handle)
        self.patch = mock.patch.dict(os.environ, {"CODEVEIL_HOME": self.home.name})
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.home.cleanup()


class Conversions(unittest.TestCase):
    def test_field_and_class(self):
        self.assertEqual(vb.field("tv_pet_name"), "tvPetName")
        self.assertEqual(vb.field("tvName"), "tvName")
        self.assertEqual(vb.field("btn2_pay"), "btn2Pay")
        self.assertEqual(vb.field("NEW_tv_notice"), "NEWTvNotice")
        self.assertEqual(vb.field("res_id_3"), "resId3")
        self.assertEqual(vb.binding_class("activity_cart"), "ActivityCartBinding")
        self.assertEqual(vb.binding_class("res_layout_2"), "ResLayout2Binding")

    def test_inverses(self):
        self.assertEqual(vb.id_of_field("tvPetName"), "tv_pet_name")
        self.assertEqual(vb.id_of_field("tvURL"), "tv_u_r_l")
        self.assertIsNone(vb.id_of_field("TvName"))
        self.assertEqual(vb.layout_of_class("ActivityCartBinding"), "activity_cart")
        self.assertIsNone(vb.layout_of_class("Binding"))


class Registry(_WithHome):
    def test_discovers_the_plugins(self):
        names = [plugin.name for plugin in view_access.registered()]
        self.assertEqual(names, ["find_view_by_id", "view_binding"])
        self.assertEqual([p.name for p in view_access.active()], names)
        self.assertEqual([p.name for p in view_access.active(["view_binding", "other"])],
                         ["view_binding"])


class ViewBinding(_WithHome):
    def test_activity_with_xml(self):
        res = _obfuscate([Block("CartActivity.kt", _read("CartActivity.kt")),
                          Block("activity_cart.xml", _read("activity_cart.xml"))])
        kotlin = res.doc.blocks[0].code
        self.assertIn("import com.pkg1.pkg3.ResLayout1Binding", kotlin)
        self.assertIn("ResLayout1Binding.inflate(layoutInflater)", kotlin)
        self.assertIn("setContentView(binding.root)", kotlin)
        self.assertIn("private lateinit var binding: ResLayout1Binding", kotlin)
        self.assertIn("binding.resId1.text = ", kotlin)
        self.assertEqual(res.doc.blocks[1].filename, "res_layout_1.xml")
        self.assertEqual(res.report.errors, [])
        restored = restore_code(kotlin, res.mapping, KOTLIN).text
        self.assertIn("binding.tvPetName.text", restored)
        self.assertIn("ActivityCartBinding.inflate(layoutInflater)", restored)
        self.assertIsNone(check_roundtrip(_read("CartActivity.kt"), kotlin, res.mapping, KOTLIN))

    def test_framework_api_is_kept(self):
        code = (
            "class ScreenX : AppCompatActivity() {\n"
            "    fun showNotice(button: Button) {\n"
            '        binding.tvNotice.text = intent.getStringExtra("petName")\n'
            "        button.setOnClickListener { binding.tvNotice.visibility = View.GONE }\n"
            "        Toast.makeText(this, R.string.notice, Toast.LENGTH_SHORT).show()\n"
            "    }\n}"
        )
        res = _obfuscate([Block("ScreenX.kt", code)])
        output = res.doc.blocks[0].code
        self.assertIn("intent.getStringExtra(", output)
        self.assertRegex(output, r"prop\d+\.setOnClickListener \{")
        self.assertIn("View.GONE", output)
        self.assertIn("Toast.makeText(this,", output)
        self.assertIn("Toast.LENGTH_SHORT).show()", output)
        for own in ("ScreenX", "showNotice", "tvNotice", "button"):
            self.assertNotIn(own, output)
        self.assertEqual(res.report.declared_but_kept, [])

    def test_receiver_forms(self):
        code = (
            "fun f() {\n    _binding!!.tvPrice.text = a\n    itemBinding?.imgPhoto = b\n"
            "    binding.tvPrice.text = c\n    binding.root\n}"
        )
        res = _obfuscate([Block("A.kt", code)])
        output = res.doc.blocks[0].code
        self.assertEqual(len(re.findall(r"\.resId1\.", output)), 2)
        self.assertIn("?.resId2 = ", output)
        self.assertIn(".root", output)
        self.assertNotIn("resId3", output)

    def test_with_binding_uses_known_ids(self):
        xml = '<TextView android:id="@+id/tv_stock_notice"/>'
        code = "fun f() { with(binding) { tvStockNotice.visibility = 0 } }"
        res = _obfuscate([Block("A.kt", code), Block("item_notice.xml", xml)])
        self.assertIn("{ resId1.visibility", res.doc.blocks[0].code)

    def test_new_stays_the_same(self):
        res = _obfuscate([Block("A.kt", "fun f() { binding.NEWTvNotice.text = R.string.NEW_notice }")])
        self.assertIn(".NEWTvNotice.", res.doc.blocks[0].code)
        self.assertIn("R.string.NEW_notice", res.doc.blocks[0].code)

    def test_prose(self):
        mapping = Mapping()
        _obfuscate([Block("activity_cart.xml", _read("activity_cart.xml"))], mapping=mapping)
        res = _obfuscate([], prompt="show tvStockNotice in ActivityCartBinding", mapping=mapping)
        self.assertEqual(res.doc.prompt, "show resId2 in ResLayout1Binding")
        self.assertEqual(restore_prose(res.doc.prompt, mapping).text,
                         "show tvStockNotice in ActivityCartBinding")


class FindViewById(_WithHome):
    def test_fragment(self):
        original = _read("DetailFragment.kt")
        res = _obfuscate([Block("DetailFragment.kt", original)])
        code = res.doc.blocks[0].code
        self.assertRegex(code, r"prop\d+\.findViewById<TextView>\(R\.id\.res_id_1\)")
        self.assertRegex(code, r"prop\d+\.findViewById\(R\.id\.res_id_2\)")
        self.assertIn("inflate(R.layout.res_layout_1,", code)
        self.assertIn("android.R.id.content", code)
        self.assertEqual(res.report.errors, [])
        self.assertIsNone(check_roundtrip(original, code, res.mapping, KOTLIN))


class DisabledPlugin(_WithHome):
    config = {"view_access": ["find_view_by_id"]}

    def test_view_binding_is_not_applied(self):
        original = _read("CartActivity.kt")
        res = _obfuscate([Block("CartActivity.kt", original)])
        code = res.doc.blocks[0].code
        self.assertNotIn("resId", code)
        self.assertNotIn("ResLayout", code)
        self.assertRegex(code, r"import com\.pkg1\.pkg3\.Cls\d+")
        self.assertRegex(code, r"Cls\d+\.inflate\(layoutInflater\)")
        self.assertIn("R.string.res_string_1", code)
        self.assertIsNone(check_roundtrip(original, code, res.mapping, KOTLIN))

    def test_find_view_by_id_stays_active(self):
        res = _obfuscate([Block("DetailFragment.kt", _read("DetailFragment.kt"))])
        self.assertIn(".findViewById<TextView>(", res.doc.blocks[0].code)


class NoPlugins(_WithHome):
    config = {"view_access": []}

    def test_no_plugin(self):
        res = _obfuscate([Block("DetailFragment.kt", _read("DetailFragment.kt"))])
        # findViewById is in the base allowlist; the ids are still resources.
        self.assertIn("findViewById<TextView>(R.id.res_id_1)", res.doc.blocks[0].code)
        self.assertNotIn("tv_pet_name", res.doc.blocks[0].code)


if __name__ == "__main__":
    unittest.main()
