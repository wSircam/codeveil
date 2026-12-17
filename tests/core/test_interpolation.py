"""String interpolation in every language (core/interpolation.py).

Outgoing: a string with an interpolation is replaced whole, so no name
inside it travels, whatever the template form, and the round trip holds.
Incoming: a string the AI writes with an interpolation gets the aliases
of its templates restored as code, and only those (escaped templates,
Groovy single quotes and Swift raw strings without hash marks stay as
they are). Synthetic names only.
"""

from __future__ import annotations

import unittest

from codeveil import languages
from codeveil.core import interpolation
from codeveil.core.mapping import Mapping
from codeveil.core.obfuscate import Block, InputDoc, obfuscate
from codeveil.core.report import check_roundtrip
from codeveil.core.restore import restore_code
from codeveil.core.textproc import Options

SECRETS = ("zorblax", "plimTotal", "quuxCount", "snarfName")

OUTGOING = (
    # Kotlin
    ("a.kt", 'fun f(zorblax: Int) = "v=$zorblax"'),
    ("a.kt", 'fun f(zorblax: Int) = "v=${zorblax + 1}"'),
    ("a.kt", 'fun f(_quuxCount: Int) = "n=$_quuxCount"'),
    ("a.kt", 'fun f(zorblax: String, plimTotal: Int) = '
             '"a=${zorblax.let { "in ${it}$plimTotal" }}"'),
    ("a.kt", 'fun f(zorblax: Int) = """\n  value $zorblax and ${zorblax * 2}\n"""'),
    ("a.kt", 'fun f(zorblax: Int) = """say "hi" ${zorblax} "" end"""'),
    ("a.kt", "fun f(zorblax: Int) = \"price ${'$'}$zorblax\""),
    ("a.kt", 'fun f(zorblax: Map<String, Int>) = "x=${zorblax["}"]}"'),
    ("a.kt", "fun f(zorblax: Int) = \"x=${if (zorblax > 0) '}' else '{'}\""),
    ("a.kt", 'fun f(zorblax: List<Int>) = "s=${zorblax.map { v -> "${v}" }.joinToString()}"'),
    # Java (no interpolation; text blocks and $ in names)
    ("A.java", 'class A { String f(int zorblax) { return """\n   v=%d\n   """.formatted(zorblax); } }'),
    ("A.java", 'class A { int quuxCount$x = 1; String f() { return "x" + quuxCount$x; } }'),
    # Groovy
    ("a.groovy", 'def f(zorblax) { "v=$zorblax" }'),
    ("a.groovy", 'def f(zorblax) { "v=$zorblax.plimTotal" }'),
    ("a.groovy", 'def f(zorblax) { "v=${zorblax.size()}" }'),
    ("a.groovy", 'def f(zorblax) { """\nv=$zorblax\n""" }'),
    ("a.groovy", "def f(zorblax) { 'no $zorblax' + zorblax }"),
    ("a.groovy", 'def f(zorblax) { "v=${-> zorblax}" }'),
    ("a.groovy", 'def f(zorblax, plimTotal) { "a=${zorblax.collect { "${it}$plimTotal" }}" }'),
    # Swift
    ("a.swift", 'func f(zorblax: Int) -> String { "v=\\(zorblax)" }'),
    ("a.swift", 'func f(zorblax: [String: Int]) -> String { "v=\\(zorblax["a)"] ?? 0)" }'),
    ("a.swift", 'func f(zorblax: Int, plimTotal: Int) -> String '
                '{ "a=\\("in \\(plimTotal)" + String(zorblax))" }'),
    ("a.swift", 'func f(zorblax: Int) -> String {\n  return """\n  v=\\(zorblax)\n  """\n}'),
    ("a.swift", 'func f(zorblax: Int) -> String { #"raw \\(not) \\#(zorblax)"# }'),
    ("a.swift", 'func f(zorblax: Int) -> String { ##"a "# \\##(zorblax)"## }'),
    ("a.swift", 'func f(zorblax: Int) -> String {\n  #"""\n  v=\\#(zorblax) "q"\n  """#\n}'),
    ("a.swift", 'func f(zorblax: [Int]) -> String { "s=\\(zorblax.map { "\\($0)" }.joined())" }'),
    ("a.swift", 'func f(zorblax: Int) -> String { "lit \\\\(zorblax) " + String(zorblax) }'),
)


class TestOutgoing(unittest.TestCase):
    def test_no_name_inside_a_template_travels(self):
        for filename, code in OUTGOING:
            with self.subTest(code=code):
                language = languages.for_file(filename)
                result = obfuscate(InputDoc("", [Block(filename, code)]), Options())
                sent = result.doc.blocks[0].code
                for secret in SECRETS:
                    self.assertNotIn(secret.lower(), sent.lower())
                self.assertIsNone(check_roundtrip(code, sent, result.mapping, language))
                self.assertEqual(restore_code(sent, result.mapping, language).text, code)


def mapping_with(*names) -> Mapping:
    """Map whose prop1, prop2... are the given real names."""
    mapping = Mapping()
    for name in names:
        mapping.ensure_symbol(name, "prop")
    return mapping


class TestIncoming(unittest.TestCase):
    def setUp(self):
        self.mapping = mapping_with("zorblax", "plimTotal")

    def restore(self, language_id, text):
        return restore_code(text, self.mapping, languages.by_id(language_id)).text

    def test_kotlin(self):
        cases = (
            ('"x=$prop1"', '"x=$zorblax"'),
            ('"x=${prop2 + 1}"', '"x=${plimTotal + 1}"'),
            ('"x=${"in $prop1"}"', '"x=${"in $zorblax"}"'),
            ('"x=${m["}"]}$prop1"', '"x=${m["}"]}$zorblax"'),
            ('"x=$prop1.prop2"', '"x=$zorblax.prop2"'),  # Kotlin: only the name
            ('"x=\\$prop1"', '"x=\\$prop1"'),  # escaped: plain text
            ('"""raw $prop1 \\$prop2"""', '"""raw $zorblax \\$plimTotal"""'),
            ('"no templates prop1"', '"no templates prop1"'),
            ('"x=${prop1"', '"x=${prop1"'),  # unterminated: kept as text
        )
        for sent, expected in cases:
            with self.subTest(sent=sent):
                self.assertEqual(self.restore("kotlin", sent), expected)

    def test_groovy(self):
        cases = (
            ('"x=$prop1.prop2"', '"x=$zorblax.plimTotal"'),
            ('"x=${prop2}"', '"x=${plimTotal}"'),
            ("'x=$prop1'", "'x=$prop1'"),  # single quotes do not interpolate
            ('"""x=$prop1"""', '"""x=$zorblax"""'),
            ('"x=\\$prop1"', '"x=\\$prop1"'),
        )
        for sent, expected in cases:
            with self.subTest(sent=sent):
                self.assertEqual(self.restore("groovy", sent), expected)

    def test_swift(self):
        cases = (
            ('"x=\\(prop1)"', '"x=\\(zorblax)"'),
            ('"x=\\("in \\(prop2)")"', '"x=\\("in \\(plimTotal)")"'),
            ('"x=\\(f(")", prop1))"', '"x=\\(f(")", zorblax))"'),
            ('"x=\\\\(prop1)"', '"x=\\\\(prop1)"'),  # escaped backslash
            ('#"x=\\(prop1) \\#(prop2)"#', '#"x=\\(prop1) \\#(plimTotal)"#'),
            ('##"x=\\#(prop1) \\##(prop2)"##', '##"x=\\#(prop1) \\##(plimTotal)"##'),
            ('"""\nx=\\(prop1)\n"""', '"""\nx=\\(zorblax)\n"""'),
        )
        for sent, expected in cases:
            with self.subTest(sent=sent):
                self.assertEqual(self.restore("swift", sent), expected)

    def test_java_has_no_templates(self):
        self.assertEqual(self.restore("java", '"x=$prop1 \\(prop1)"'), '"x=$prop1 \\(prop1)"')

    def test_strings_and_terms_inside_templates(self):
        self.mapping.ensure_string('"secret"')
        self.mapping.ensure_term("acme")
        self.assertEqual(self.restore("kotlin", '"a ${f("STR_1")} TERM_1"'),
                         '"a ${f("secret")} acme"')

    def test_a_name_that_is_not_simple_gets_braces(self):
        self.mapping = mapping_with("snarf name")
        self.assertEqual(self.restore("kotlin", '"x=$prop1!"'), '"x=${`snarf name`}!"')

    def test_unknown_and_new_names_are_reported(self):
        result = restore_code('"a=$prop9 ${NEW_total}"', self.mapping,
                              languages.by_id("kotlin"))
        self.assertIn("prop9", result.unknown_aliases)
        self.assertIn("NEW_total", result.new_names)


class TestSplit(unittest.TestCase):
    def test_parts_join_back(self):
        kotlin = languages.by_id("kotlin")
        literal = '"a $b ${c + "}"} d"'
        parts = interpolation.split(literal, kotlin)
        self.assertEqual(parts, [("text", '"a $'), ("name", "b"), ("text", " ${"),
                                 ("expr", 'c + "}"'), ("text", '} d"')])
        self.assertEqual("".join(text for _, text in parts), literal)

    def test_no_interpolation(self):
        self.assertEqual(interpolation.split('"a $b"', languages.by_id("java")),
                         [("text", '"a $b"')])


if __name__ == "__main__":
    unittest.main()
