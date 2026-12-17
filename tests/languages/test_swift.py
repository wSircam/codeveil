"""Tests for the Swift lexer and classification."""

from __future__ import annotations

import random
import unittest
from pathlib import Path

from codeveil.core.lexer import (
    TOKEN_COMMENT,
    TOKEN_IDENT,
    TOKEN_NUMBER,
    TOKEN_PUNCT,
    TOKEN_STRING,
)
from codeveil.languages.swift.lexer import tokenize
from codeveil.languages.swift.symbols import scan_symbols
from repo_paths import TESTS_DIR

FIXTURES_DIR = Path(TESTS_DIR) / "fixtures"
RANDOM_ALPHABET = [
    "a", "Z", "_", "0", "1", '"', "'", "`", "$", "{", "}", "(", ")",
    "/", "*", "\\", ".", ":", "@", "#", "\n", "\r", "\t", " ", '"""',
    "\\(", "#\"", "\"#", "0x", "p", "#/", "/#", "[", "]", "=",
]


def texts(source):
    return [(t.type, t.text) for t in tokenize(source) if t.type != "WS"]


class Lossless(unittest.TestCase):
    """The concatenation of tokens reproduces the exact input."""

    def test_fixtures(self):
        fixtures = sorted(FIXTURES_DIR.glob("*.swift"))
        self.assertGreaterEqual(len(fixtures), 2)
        for path in fixtures:
            with self.subTest(fixture=path.name):
                source = path.read_text(encoding="utf-8")
                self.assertEqual("".join(t.text for t in tokenize(source)), source)

    def test_200_random_strings(self):
        generator = random.Random(20261120)
        for index in range(200):
            source = "".join(
                generator.choice(RANDOM_ALPHABET)
                for _ in range(generator.randint(0, 60))
            )
            with self.subTest(index=index):
                tokens = tokenize(source)
                self.assertEqual("".join(t.text for t in tokens), source)

    def test_odd_inputs(self):
        for source in ["", '"', '"""', "#", '#"', '##"""', "\\(", '"\\(', "/*", "0x", "`"]:
            with self.subTest(source=source):
                self.assertEqual("".join(t.text for t in tokenize(source)), source)


class Comments(unittest.TestCase):
    def test_line_without_break(self):
        self.assertEqual(texts("x // note\ny")[1], (TOKEN_COMMENT, "// note"))

    def test_nested_block(self):
        source = "/* a /* b */ c */x"
        self.assertEqual(texts(source)[0], (TOKEN_COMMENT, "/* a /* b */ c */"))
        self.assertEqual(texts(source)[1], (TOKEN_IDENT, "x"))


class Strings(unittest.TestCase):
    def test_interpolation_with_nested_quotes(self):
        source = '"Hello \\(name ?? "anonymous") (\\(n))" + x'
        self.assertEqual(texts(source)[0], (TOKEN_STRING, source[: source.index(" + x")]))

    def test_does_not_cross_a_line_break(self):
        self.assertEqual(texts('"abc\nx')[0], (TOKEN_STRING, '"abc'))

    def test_multiline(self):
        source = 'let t = """\nline "one"\n\\(a)\n"""\nx'
        self.assertIn((TOKEN_STRING, '"""\nline "one"\n\\(a)\n"""'), texts(source))

    def test_raw_with_quotes_and_backslashes(self):
        source = 'let r = #"^\\d+ "x" $"#; y'
        self.assertIn((TOKEN_STRING, '#"^\\d+ "x" $"#'), texts(source))

    def test_double_raw_and_multiline(self):
        source = 'a ##"""\n"# inside\n"""## b'
        self.assertEqual(texts(source)[1], (TOKEN_STRING, '##"""\n"# inside\n"""##'))

    def test_raw_interpolation(self):
        source = '#"v: \\#(x + ")")"#'
        self.assertEqual(texts(source), [(TOKEN_STRING, source)])

    def test_single_quote_is_punct(self):
        self.assertEqual(texts("'a'")[0], (TOKEN_PUNCT, "'"))


class RegexLiterals(unittest.TestCase):
    def test_bare_regex_after_operator_or_bracket(self):
        for source, regex in (
            ("let re = /(\\d+)-(?<year>\\w+)/", "/(\\d+)-(?<year>\\w+)/"),
            ("match(/a b/)", "/a b/"),
            ("return /x[/]y/", "/x[/]y/"),
            ("case /\\//: break", "/\\//"),
        ):
            with self.subTest(source=source):
                self.assertIn((TOKEN_STRING, regex), texts(source))

    def test_division_is_not_a_regex(self):
        for source in (
            "let half = total / 2 / count",
            "let r = a /b/ c",
            "x = (a + b)/2/3",
            "return / x/",
            "let y = values[0]/2/scale",
            "let z = f(/ 2)",
            "let w = (/x\n/)",
        ):
            with self.subTest(source=source):
                self.assertNotIn(TOKEN_STRING, [kind for kind, _ in texts(source)])

    def test_extended_regex(self):
        self.assertEqual(texts("#/user: (\\w+)/#")[0], (TOKEN_STRING, "#/user: (\\w+)/#"))
        self.assertEqual(texts("##/a/#b/##")[0], (TOKEN_STRING, "##/a/#b/##"))

    def test_multiline_extended_regex(self):
        source = "#/\n  (?<user>\\w+) # name\n/#"
        self.assertEqual(texts("let p = " + source)[-1], (TOKEN_STRING, source))

    def test_unclosed_extended_regex_stops_at_the_line_break(self):
        self.assertEqual(
            texts("#/open\nnext"), [(TOKEN_STRING, "#/open"), (TOKEN_IDENT, "next")]
        )


class Underscores(unittest.TestCase):
    def test_leading_underscore_is_split(self):
        self.assertEqual(
            texts("self._counter"),
            [(TOKEN_IDENT, "self"), (TOKEN_PUNCT, "."), (TOKEN_PUNCT, "_"),
             (TOKEN_IDENT, "counter")],
        )

    def test_wildcard_and_digits_stay_ident(self):
        self.assertEqual(texts("_ = _1"), [(TOKEN_IDENT, "_"), (TOKEN_PUNCT, "="), (TOKEN_IDENT, "_1")])

    def test_inner_underscore_is_kept(self):
        self.assertEqual(texts("snake_case"), [(TOKEN_IDENT, "snake_case")])


class Others(unittest.TestCase):
    def test_directive_and_attribute(self):
        self.assertEqual(
            texts("#if DEBUG @objc"),
            [(TOKEN_PUNCT, "#"), (TOKEN_IDENT, "if"), (TOKEN_IDENT, "DEBUG"),
             (TOKEN_PUNCT, "@"), (TOKEN_IDENT, "objc")],
        )

    def test_backticks(self):
        self.assertEqual(texts("var `default` = 1")[1], (TOKEN_IDENT, "`default`"))

    def test_numbers(self):
        for source in ("0x1F", "0b1010", "0o17", "1_000", "2.5e3", "0x1.8p3"):
            with self.subTest(source=source):
                self.assertEqual(texts(source), [(TOKEN_NUMBER, source)])

    def test_hex_followed_by_property(self):
        self.assertEqual(texts("0xFF.description")[0], (TOKEN_NUMBER, "0xFF"))

    def test_range(self):
        self.assertEqual(texts("1..<5")[0], (TOKEN_NUMBER, "1"))

    def test_closure_shorthand(self):
        self.assertEqual(texts("$0"), [(TOKEN_PUNCT, "$"), (TOKEN_NUMBER, "0")])


def kinds(source):
    return {name: entry[1] for name, entry in scan_symbols(tokenize(source)).items()}


def entry(source, name):
    return scan_symbols(tokenize(source))[name]


class Classification(unittest.TestCase):
    def test_types(self):
        source = (
            "class A {}\nstruct B {}\nenum C {}\nprotocol D {}\n"
            "typealias E = Int\nactor F {}"
        )
        for name in "ABCDEF":
            with self.subTest(name=name):
                self.assertEqual(entry(source, name), (4, "Cls"))

    def test_extension_is_not_a_declaration(self):
        self.assertEqual(entry("extension Book {}", "Book"), (2, "Cls"))

    def test_func(self):
        self.assertEqual(entry("func searchBook<T>(x: T) {}", "searchBook"), (4, "fn"))

    def test_class_func_does_not_declare_func(self):
        self.assertEqual(entry("class func create() {}", "create"), (4, "fn"))
        self.assertEqual(entry("class func create() {}", "func")[0], 1)

    def test_let_var(self):
        self.assertEqual(entry("let bookTitle = 1", "bookTitle"), (3, "prop"))
        self.assertEqual(entry("var pages = 1", "pages"), (3, "prop"))
        self.assertEqual(entry("if let book = x {}", "book"), (3, "prop"))

    def test_static_let_constant(self):
        self.assertEqual(entry("static let MAX_BOOKS = 5", "MAX_BOOKS"), (3, "CONST"))
        self.assertEqual(entry("static let shared = 5", "shared"), (3, "prop"))
        self.assertEqual(entry("let MAX_BOOKS = 5", "MAX_BOOKS"), (3, "prop"))

    def test_enum_case(self):
        source = "enum E {\n case inStock, lent(days: Int), missing\n case RESERVED\n}"
        found = kinds(source)
        self.assertEqual(found["inStock"], "prop")
        self.assertEqual(found["lent"], "prop")
        self.assertEqual(found["missing"], "prop")
        self.assertEqual(found["RESERVED"], "CONST")
        self.assertEqual(entry(source, "missing")[0], 3)

    def test_destructuring(self):
        source = "let (payload, reply) = x"
        self.assertEqual(entry(source, "payload"), (3, "prop"))
        self.assertEqual(entry(source, "reply"), (3, "prop"))

    def test_calls(self):
        found = kinds("let a = Book(x)\nlet b = fetchItems(x)")
        self.assertEqual(found["Book"], "Cls")
        self.assertEqual(found["fetchItems"], "fn")

    def test_import(self):
        self.assertEqual(entry("import LibraryKit", "LibraryKit"), (0, "pkg"))
        self.assertEqual(entry("import struct LibraryKit.Shelf", "LibraryKit"), (0, "pkg"))
        self.assertEqual(entry("import struct LibraryKit.Shelf", "Shelf"), (1, "Cls"))

    def test_init_is_not_a_name(self):
        self.assertEqual(entry("init(bookTitle: String) {}", "bookTitle")[1], "prop")

    def test_never_raises(self):
        self.assertIsInstance(scan_symbols(tokenize("case , ) let ( func")), dict)


if __name__ == "__main__":
    unittest.main()


class FoundationNames(unittest.TestCase):
    """NSError labels, its userInfo keys and FloatingPointRoundingRule cases
    are Apple/stdlib API, not project names."""

    def test_error_and_rounding_names_stay(self):
        from codeveil.core.obfuscate import Block, InputDoc, obfuscate
        from codeveil.core.textproc import Options
        code = ("final class Ledger {\n"
                "    func fail(_ amount: Double) throws -> Double {\n"
                "        if amount < 0 { throw NSError(domain: \"x\", code: 1, "
                "userInfo: [NSLocalizedDescriptionKey: \"bad\"]) }\n"
                "        return amount.rounded(.toNearestOrAwayFromZero)\n"
                "    }\n"
                "}\n")
        out = obfuscate(InputDoc("", [Block("Ledger.swift", code)]), Options()).doc.blocks[0].code
        self.assertIn("NSError(domain: \"STR_1\", code: 1, userInfo: [NSLocalizedDescriptionKey:", out)
        self.assertIn(".rounded(.toNearestOrAwayFromZero)", out)
        self.assertNotIn("Ledger", out)
