"""Import aliases and full routes in the code do not block the send. Fictional names."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from codeveil.core.obfuscate import Block, InputDoc, obfuscate
from codeveil.core.textproc import Options


def _run(filename, code):
    result = obfuscate(InputDoc(prompt="", blocks=[Block(filename, code)]), Options())
    return result, result.doc.blocks[0].code


class ImportAliases(unittest.TestCase):
    def test_local_name_of_a_kept_import_gets_the_body_alias(self):
        result, code = _run("Shelf.kt", (
            "import android.provider.Settings as ShelfSettings\n"
            "fun open() = ShelfSettings.ACTION_SETTINGS\n"))
        self.assertEqual(result.report.errors, [])
        self.assertIn("import android.provider.Settings as ", code)
        self.assertNotIn("ShelfSettings", code)

    def test_r_stays_r_in_an_aliased_project_import(self):
        result, code = _run("Shelf.kt", (
            "package com.bookshop.shelf\n"
            "import com.bookshop.core.ui.R as ShelfUiR\n"
            "fun title() = ShelfUiR.string.shelf_title\n"))
        self.assertEqual(result.report.errors, [])
        self.assertRegex(code, r"import com(\.pkg\d+)+\.R as Cls\d+")
        self.assertNotIn("ShelfUiR", code)


class FullRoutesInCode(unittest.TestCase):
    def test_java_class_literal_with_full_route(self):
        result, code = _run("Shelf.java", (
            "package org.bookshop.error;\n"
            "import org.bookshop.MainActivity;\n"
            "class Shelf { void go() { start(org.bookshop.MainActivity.class); } }\n"))
        self.assertEqual(result.report.errors, [])
        self.assertIn("start(org.pkg", code)

    def test_kotlin_typealias_to_a_full_route(self):
        result, code = _run("Shelf.kt", (
            "package com.bookshop.anki\n"
            "typealias ShelfString = com.bookshop.anki.common.R.string\n"))
        self.assertEqual(result.report.errors, [])
        self.assertIn("= com.pkg", code)

    def test_a_variable_named_like_a_first_segment_is_still_aliased(self):
        _result, code = _run("Shelf.kt", (
            "package com.bookshop.shelf\n"
            "val app = Shelf()\n"
            "fun f() = app.start()\n"))
        self.assertNotIn("app.", code)


class PlatformRoutesInCode(unittest.TestCase):
    def test_a_platform_class_written_in_full_keeps_its_route(self):
        result, code = _run("Shelf.java", (
            "class Shelf { void go(Context c) {\n"
            "  android.widget.Toast.makeText(c, \"hi\", android.widget.Toast.LENGTH_SHORT).show();\n"
            "  com.squareup.moshi.Moshi parser = new com.squareup.moshi.Moshi.Builder().build();\n"
            "} }\n"))
        self.assertEqual(result.report.errors, [])
        self.assertIn("android.widget.Toast.makeText", code)
        self.assertIn("new com.squareup.moshi.Moshi.Builder()", code)

    def test_a_project_word_in_a_platform_route_is_a_warning_not_a_leak(self):
        result, code = _run("Shelf.java", (
            "package com.bookshop.widget;\n"
            "class Shelf { void go(Context c) { android.widget.Toast.makeText(c, 1, 0); } }\n"))
        self.assertEqual(result.report.errors, [])
        self.assertIn("widget", result.report.plain_words_matching)
        self.assertIn("android.widget.Toast", code)
        self.assertNotIn("bookshop", code)

    def test_a_platform_class_named_like_a_project_class_is_aliased(self):
        result, code = _run("Shelf.java", (
            "class Shelf {\n"
            "  @interface Moshi {}\n"
            "  @Moshi void read() { com.squareup.moshi.Moshi p = new com.squareup.moshi.Moshi.Builder().build(); }\n"
            "}\n"))
        self.assertEqual(result.report.errors, [])
        self.assertNotIn("Moshi ", code)
        self.assertIn("com.squareup.moshi.Cls", code)


if __name__ == "__main__":
    unittest.main()
