"""Java and Groovy (.gradle): languages of the Android profile. Fictional names."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from codeveil import lenguajes
from codeveil.checks import check_allowlist
from codeveil.lenguajes import perfiles
from codeveil.lenguajes.groovy import tokenize
from codeveil.obfuscate import Block, InputDoc, obfuscate
from codeveil.restore import restore_code
from codeveil.textproc import Options

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "android")


def _read(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as handle:
        return handle.read()


def _obfuscate(name):
    result = obfuscate(InputDoc(prompt="", blocks=[Block(name, _read(name))]), Options())
    return result, result.doc.blocks[0].code


class Registry(unittest.TestCase):
    def test_extensions(self):
        self.assertEqual(lenguajes.por_nombre_archivo("A.java").id, "java")
        self.assertEqual(lenguajes.por_nombre_archivo("build.gradle").id, "groovy")
        self.assertEqual(lenguajes.por_nombre_archivo("build.gradle.kts").id, "kotlin")
        self.assertEqual(lenguajes.por_nombre_archivo("A.kt").id, "kotlin")

    def test_android_profile_accepts(self):
        self.assertEqual(
            perfiles.ANDROID.extensiones(),
            [".kt", ".kts", ".java", ".gradle", ".groovy", ".xml"],
        )
        self.assertFalse(perfiles.IOS.acepta("A.java"))

    def test_valid_lists(self):
        self.assertEqual(check_allowlist(), [])


class GroovyLexer(unittest.TestCase):
    def test_lossless_and_single_quotes(self):
        source = "implementation 'a.b:c:1.0'\nx = '''m\nl'''\nf('it\'s')\n'sin cierre"
        tokens = tokenize(source)
        self.assertEqual("".join(t.text for t in tokens), source)
        strings = [t.text for t in tokens if t.type == "STRING"]
        self.assertEqual(strings[0], "'a.b:c:1.0'")
        self.assertEqual(strings[1], "'''m\nl'''")


class GradleGroovyObfuscation(unittest.TestCase):
    def test_obfuscation_and_round_trip(self):
        result, code = _obfuscate("build.gradle")
        for shown in ("implementation", "dependencies", "compileSdk", "defaultConfig", "def "):
            self.assertIn(shown, code)
        for hidden in ("petland", "store", "cart", "storeUrl", "junit", "core-ktx"):
            self.assertNotIn(hidden, code)
        restored = restore_code(code, result.mapping, lenguajes.por_id("groovy"))
        self.assertEqual(restored.text,
                         _read("build.gradle"))

    def test_kts_keeps_dsl(self):
        kts = 'plugins { id("com.android.application") }\ndependencies { implementation("a.b:c:1") }\n'
        result = obfuscate(InputDoc(prompt="", blocks=[Block("build.gradle.kts", kts)]), Options())
        code = result.doc.blocks[0].code
        self.assertIn("plugins", code)
        self.assertIn("implementation", code)


class JavaObfuscation(unittest.TestCase):
    def test_obfuscation_and_round_trip(self):
        result, code = _obfuscate("CartActivityJava.java")
        for shown in ("public class", "private static final int", "extends", "void", "@Override",
                        "findViewById", "Bundle", "TextView"):
            self.assertIn(shown, code)
        for hidden in ("CartActivityJava", "MAX_PRODUCTS", "showNotice", "Products", "Too many"):
            self.assertNotIn(hidden, code)
        restored = restore_code(code, result.mapping, lenguajes.por_id("java"))
        self.assertEqual(restored.text,
                         _read("CartActivityJava.java"))


if __name__ == "__main__":
    unittest.main()


import json
import shutil
import subprocess

NODE = shutil.which("node")
WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "codeveil", "web")


@unittest.skipUnless(NODE, "node is not installed")
class SortByUsage(unittest.TestCase):
    def test_most_used_first_and_stable_ties(self):
        script = (
            'const fs=require("fs"),vm=require("vm");const ctx={};vm.createContext(ctx);'
            'vm.runInContext(fs.readFileSync(process.argv[1],"utf8"),ctx);'
            'process.stdout.write(vm.runInContext(`JSON.stringify(['
            'sortByUsage([".kt",".kts",".java",".gradle",".xml"],{".gradle":3,".java":1,".xml":1}),'
            'sortByUsage([".kt",".xml"],{})])`,ctx));'
        )
        output = subprocess.run(
            [NODE, "-e", script, os.path.join(WEB, "perfiles.js")],
            capture_output=True, text=True, timeout=30, check=True,
        )
        self.assertEqual(json.loads(output.stdout), [
            [".gradle", ".java", ".xml", ".kt", ".kts"], [".kt", ".xml"],
        ])
