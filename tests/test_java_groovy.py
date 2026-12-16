"""Java and Groovy (.gradle): lexers, lists and registry. Fictional names."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from codeveil import languages
from codeveil.core.checks import check_allowlist
from codeveil.languages.groovy import tokenize
from codeveil.core.obfuscate import Block, InputDoc, obfuscate
from codeveil.core.restore import restore_code
from codeveil.core.textproc import Options

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "android")


def _read(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as handle:
        return handle.read()


def _obfuscate(name):
    result = obfuscate(InputDoc(prompt="", blocks=[Block(name, _read(name))]), Options())
    return result, result.doc.blocks[0].code


class Registry(unittest.TestCase):
    def test_extensions(self):
        self.assertEqual(languages.by_filename("A.java").id, "java")
        self.assertEqual(languages.by_filename("build.gradle").id, "groovy")
        self.assertEqual(languages.by_filename("build.gradle.kts").id, "kotlin")
        self.assertEqual(languages.by_filename("A.kt").id, "kotlin")

    def test_groovy_extensions(self):
        self.assertEqual(languages.by_filename("A.groovy").id, "groovy")
        self.assertEqual(languages.by_filename("settings.gradle").id, "groovy")

    def test_valid_lists(self):
        self.assertEqual(check_allowlist(), [])


class GroovyLexer(unittest.TestCase):
    def test_lossless_and_single_quotes(self):
        source = "implementation 'a.b:c:1.0'\nx = '''m\nl'''\nf('it\'s')\n'unclosed"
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
        restored = restore_code(code, result.mapping, languages.by_id("groovy"))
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
        restored = restore_code(code, result.mapping, languages.by_id("java"))
        self.assertEqual(restored.text,
                         _read("CartActivityJava.java"))


if __name__ == "__main__":
    unittest.main()


class JdkNamesAreKept(unittest.TestCase):
    """Owner test (2026-12-16): Double.parseDouble was aliased in a Java
    snippet, so the AI had to guess what the call did. JDK names (java.lang
    types used without an import, exceptions, common methods) stay; the
    project's own names are still aliased."""

    CODE = (
        "package com.quillmark.ledger;\n\n"
        "public class TallyBook {\n"
        "    public double settle(String raw) {\n"
        "        try {\n"
        "            double amount = Double.parseDouble(raw.trim());\n"
        "            int count = Integer.parseInt(raw.substring(0, 1));\n"
        "            StringBuilder sb = new StringBuilder();\n"
        "            sb.append(String.format(\"%d\", count)).append(Math.max(amount, 0.0));\n"
        "            System.out.println(sb.toString());\n"
        "            return BigDecimal.valueOf(amount).setScale(2, RoundingMode.HALF_UP).doubleValue();\n"
        "        } catch (NumberFormatException e) {\n"
        "            throw new IllegalArgumentException(e.getMessage(), e);\n"
        "        }\n"
        "    }\n"
        "}\n")

    def test_jdk_calls_and_exceptions_stay(self):
        result = obfuscate(InputDoc(prompt="", blocks=[Block("TallyBook.java", self.CODE)]), Options())
        code = result.doc.blocks[0].code
        for kept in ("Double.parseDouble(raw.trim())", "Integer.parseInt(raw.substring(0, 1))",
                     "new StringBuilder()", "String.format(", "Math.max(", "System.out.println(",
                     "BigDecimal.valueOf(", "setScale(2, RoundingMode.HALF_UP).doubleValue()",
                     "catch (NumberFormatException e)", "new IllegalArgumentException(e.getMessage(), e)"):
            self.assertIn(kept, code)
        for secret in ("quillmark", "ledger", "TallyBook", "settle"):
            self.assertNotIn(secret, code)
        self.assertEqual(restore_code(code, result.mapping).text, self.CODE)


class PackageRoutesAreNotHosts(unittest.TestCase):
    """Found on a public Java PR (retrofit): `import java.net.URI;` made the
    leak scan report "host name in the output" (java.net), which blocks the
    send. A route that continues with ".Name" is not a host."""

    def test_java_net_import_is_not_a_leak(self):
        code = ("import java.net.URI;\nimport android.net.Uri;\n\n"
                "class Linker {\n    URI target(Uri from) { return URI.create(from.toString()); }\n}\n")
        result = obfuscate(InputDoc(prompt="", blocks=[Block("Linker.java", code)]), Options())
        self.assertEqual(result.report.leaks, [])
        self.assertIn("import java.net.URI;", result.doc.blocks[0].code)

    def test_real_hosts_are_still_found(self):
        from codeveil.core.report import HOST_RE
        self.assertEqual(HOST_RE.findall("call api.example.com. then shop.mx/x"),
                         ["api.example.com", "shop.mx"])
