"""Tests for report.py (leak scan and round-trip check).

Covers: comment with a URL, a term that survives, a 10-digit number, the
NEW_ rule, allowed names without a leak, emails, IPv4, hosts with
.com/.mx/.net/.org, messages without the original text, warnings and the
round-trip check with the real restore_code.
"""

from __future__ import annotations

import os
import unittest

from codeveil.core.allowlist import Allowlist
from codeveil.core.mapping import Mapping
from codeveil.core.obfuscate import Block, InputDoc, obfuscate
from codeveil.core.report import add_network, check_roundtrip, scan_leaks
from codeveil.core.textproc import Options, Report

from codeveil import languages  # noqa: E402

# There is no default language: the Kotlin lexer is named explicitly.
KOTLIN = languages.by_id("kotlin")

# The tests check the Kotlin lists: there is no default language.
KOTLIN_UNITS = ("kotlin",)


def _fixture_code(name: str) -> str:
    path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "fixtures", name
    )
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class TestNetworkLeaks(unittest.TestCase):
    """Network values in a kept comment become markers instead of leaks."""

    def check(self, code, marker, value):
        result = obfuscate(InputDoc(prompt="", blocks=[Block("Example.kt", code)]), Options())
        text = result.doc.blocks[0].code
        self.assertIn(marker, text)
        self.assertNotIn(value, text)
        self.assertEqual(result.report.errors, [])
        self.assertEqual(result.mapping.network[value], marker)

    def test_url_in_comment_becomes_a_marker(self):
        self.check("class Example {\n    //@ai see https://x.com/a\n}", "URL_1", "https://x.com/a")

    def test_host_becomes_a_marker(self):
        self.check("//@ai site example.net today\nclass Example {}", "HOST_1", "example.net")

    def test_email_becomes_a_marker(self):
        self.check("//@ai contact sales@test.mx today\n", "EMAIL_1", "sales@test.mx")

    def test_ipv4_becomes_a_marker(self):
        self.check("//@ai ip 10.0.0.1 here\n", "IP_1", "10.0.0.1")

    def test_raw_network_value_is_still_a_leak(self):
        # The scan itself is unchanged: a value that reaches the output is an error.
        report = Report()
        add_network("see https://x.com/a", report)
        self.assertTrue(any("URL" in error for error in report.errors))


class TestPlainWordsConsistency(unittest.TestCase):
    """plain_words_matching only excuses lowercase words."""

    def _scan(self, prompt, plain):
        original = InputDoc(
            prompt=prompt,
            blocks=[Block("Payments.kt", "class Payments { val amount = 1 }")],
        )
        obfuscated = InputDoc(
            prompt=prompt, blocks=[Block("Cls1.kt", "class Cls1 { val prop1 = 1 }")]
        )
        mapping = Mapping()
        mapping.ensure_symbol("Payments", "Cls")
        mapping.ensure_symbol("amount", "prop")
        report = Report()
        report.plain_words_matching.extend(plain)
        scan_leaks(original, obfuscated, mapping, Allowlist.load_default(active_units=KOTLIN_UNITS), report)
        return report

    def test_lowercase_in_plain_is_not_an_error(self):
        report = self._scan("the total amount", ["amount"])
        self.assertEqual(report.errors, [])
        self.assertTrue(
            any("plain_words_matching" in warning for warning in report.warnings)
        )

    def test_capital_in_plain_is_an_error(self):
        report = self._scan("review Payments", ["Payments"])
        self.assertEqual(len(report.errors), 1)
        self.assertIn("original name", report.errors[0])
        self.assertNotIn("Payments", report.errors[0])

    def test_prompt_with_simple_pascal_gives_no_leak(self):
        result = obfuscate(
            InputDoc(
                prompt="Review Payment and the class Foo",
                blocks=[Block("Foo.kt", "class Foo { fun fooBar(p: Payment) {} }")],
            ),
            Options(),
        )
        self.assertEqual(result.report.errors, [])


class TestTermSurvives(unittest.TestCase):
    """A term that survives produces an error."""

    def test_term_as_a_substring(self):
        # "sun" is not replaced inside "sunny" (word boundary in prose),
        # but the scan detects it as a substring.
        result = obfuscate(
            InputDoc(prompt="review the sunny", blocks=[], terms=["sun"]),
            Options(),
        )
        self.assertTrue(
            any("sensitive term" in error for error in result.report.errors)
        )

    def test_term_without_a_leak_is_not_an_error(self):
        result = obfuscate(
            InputDoc(prompt="review the shop", blocks=[], terms=["shop"]),
            Options(),
        )
        self.assertEqual(result.report.errors, [])


class TestLongNumber(unittest.TestCase):
    """A 10-digit number produces a warning."""

    def test_10_digit_number(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Example.kt", "val ref = 1234567890\n")],
            ),
            Options(),
        )
        self.assertEqual(result.report.errors, [])
        self.assertTrue(
            any("digits" in warning for warning in result.report.warnings)
        )


class TestOriginalName(unittest.TestCase):
    """An original name leak is detected without real text in the message."""

    def test_original_name_in_the_output(self):
        original = InputDoc(prompt="", blocks=[Block("Payments.kt", "class Payments {}")])
        # Simulates an obfuscation failure: the name stays in the output.
        obfuscated = InputDoc(prompt="", blocks=[Block("Cls1.kt", "class Payments {}")])
        mapping = Mapping()
        alias = mapping.ensure_symbol("Payments", "Cls")
        from codeveil.core.textproc import Report

        report = Report()
        allowlist = type(
            "EmptyAllowlist",
            (),
            {"keeps": lambda self, name: False, "terms": ()},
        )()
        scan_leaks(original, obfuscated, mapping, allowlist, report)
        self.assertTrue(
            any("original name" in error for error in report.errors)
        )
        self.assertTrue(any(alias in error for error in report.errors))
        self.assertFalse(
            any("Payments" in error for error in report.errors)
        )

    def test_kept_name_is_not_a_leak(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Example.kt", "class Helper {}")],
            ),
            Options(extra_keep=frozenset(("Helper",))),
        )
        self.assertEqual(result.report.errors, [])
        self.assertTrue(
            any(
                "declared_but_kept" in warning
                for warning in result.report.warnings
            )
        )


class TestNewIgnored(unittest.TestCase):
    """NEW_ identifiers are ignored in all scans."""

    def test_new_in_code_without_a_leak(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Example.kt", "val x = NEW_amount\n")],
                terms=["amount"],
            ),
            Options(),
        )
        self.assertEqual(result.report.errors, [])

    def test_new_in_prompt_without_a_leak(self):
        result = obfuscate(
            InputDoc(prompt="add NEW_amount to the flow", blocks=[]),
            Options(),
        )
        self.assertEqual(result.report.errors, [])


class TestWarnings(unittest.TestCase):
    """Warnings for report lists and interpolated strings."""

    def test_interpolation(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Example.kt", 'val a = "x = $name"\n')],
            ),
            Options(),
        )
        self.assertTrue(
            any("interpolation" in warning for warning in result.report.warnings)
        )

    def test_new_in_prompt(self):
        result = obfuscate(
            InputDoc(prompt="validate the validateQuota", blocks=[]),
            Options(),
        )
        self.assertTrue(
            any("new_in_prompt" in warning for warning in result.report.warnings)
        )

    def test_plain_words_without_an_error_and_with_a_warning(self):
        result = obfuscate(
            InputDoc(
                prompt="the price is used",
                blocks=[Block("Example.kt", "class Example { fun x(price: String) {} }")],
            ),
            Options(),
        )
        self.assertFalse(
            any("leak" in error for error in result.report.errors)
        )
        self.assertTrue(
            any("plain_words_matching" in warning for warning in result.report.warnings)
        )


class TestRoundTrip(unittest.TestCase):
    """check_roundtrip with the real restore_code."""

    def _docs(self):
        """Fixtures: golden example and the two folder fixtures."""
        golden = InputDoc(
            prompt=(
                "`searchBooks` in BookRepository calls `BookApi.search`. "
                "I want to add a language parameter that travels to the API."
            ),
            blocks=[
                Block(
                    "BookRepository.kt",
                    "package com.shop.books\n"
                    "\n"
                    "import javax.inject.Inject\n"
                    "\n"
                    "class BookRepository @Inject constructor(private val api: BookApi) {\n"
                    "    // gets books from the server\n"
                    "    fun searchBooks(title: String): List<Book> {\n"
                    '        println("hello searching $title")\n'
                    "        return api.search(title)\n"
                    "    }\n"
                    "}",
                ),
                Block(
                    "BookApi.kt",
                    "package com.shop.books\n\n"
                    "interface BookApi {\n"
                    '    @GET("books/search")\n'
                    '    fun search(@Query("title") title: String): List<Book>\n'
                    "}",
                ),
                Block("pet_tests.kt", _fixture_code("pet_tests.kt")),
                Block("pets.kt", _fixture_code("pets.kt")),
            ],
            terms=["pet"],
        )
        return golden

    def test_each_fixture_returns_none(self):
        doc = self._docs()
        result = obfuscate(doc, Options())
        for original, obfuscated in zip(doc.blocks, result.doc.blocks):
            self.assertIsNone(
                check_roundtrip(original.code, obfuscated.code, result.mapping, KOTLIN),
                "block %s" % obfuscated.filename,
            )

    def test_empty_text_returns_none(self):
        self.assertIsNone(check_roundtrip("", "", Mapping(), KOTLIN))

    def test_new_is_restored_the_same(self):
        code = "val x = NEW_amount\n"
        self.assertIsNone(check_roundtrip(code, code, Mapping(), KOTLIN))

    def test_corruption_gives_a_message_with_an_index(self):
        doc = self._docs()
        result = obfuscate(doc, Options())
        corrupted = result.doc.blocks[0].code.replace("fn1", "fn2")
        message = check_roundtrip(
            doc.blocks[0].code, corrupted, result.mapping
        , KOTLIN)
        self.assertIsNotNone(message)
        self.assertIn("position", message)
        self.assertRegex(message, r"position \d+")
        self.assertIn("type", message)
        # Never the text: neither the original name nor the corrupted alias.
        self.assertNotIn("searchBooks", message)
        self.assertNotIn("fn1", message)
        self.assertNotIn("fn2", message)

    def test_corruption_indicates_the_token_type(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Example.kt", 'val a = "hello"\n')],
            ),
            Options(),
        )
        corrupted = result.doc.blocks[0].code.replace("STR_1", "STR_9")
        message = check_roundtrip(
            'val a = "hello"\n', corrupted, result.mapping
        , KOTLIN)
        self.assertIsNotNone(message)
        self.assertIn("STRING", message)

    def test_corruption_that_changes_the_count(self):
        result = obfuscate(
            InputDoc(prompt="", blocks=[Block("Example.kt", "val x = 1\n")]),
            Options(),
        )
        corrupted = result.doc.blocks[0].code.replace("val x = 1", "val = 1")
        message = check_roundtrip("val x = 1\n", corrupted, result.mapping, KOTLIN)
        self.assertIsNotNone(message)
        self.assertIn("IDENT", message)


class TestKeptPackageSegment(unittest.TestCase):
    """A `view` parameter next to `import android.view.*` is not a leak: the
    `view` segment of the import is kept by the allowlist prefix."""

    def _obfuscate(self, code):
        return obfuscate(
            InputDoc(prompt="", blocks=[Block("Screen.kt", code)]), Options()
        )

    def test_view_parameter_with_a_class_import(self):
        res = self._obfuscate(
            "import android.view.View\n\nclass Screen {\n"
            "    fun f(view: View) { view.alpha = 1f }\n}\n"
        )
        code = res.doc.blocks[0].code
        self.assertIn("import android.view.View", code)
        self.assertNotIn("(view:", code)
        self.assertEqual(res.report.errors, [])

    def test_view_parameter_with_a_star_import(self):
        res = self._obfuscate("import android.view.*\n\nfun f(view: View) { println(view) }\n")
        self.assertIn("import android.view.*", res.doc.blocks[0].code)
        self.assertEqual(res.report.errors, [])

    def test_import_alias_gets_the_same_alias_as_the_body(self):
        # The local name of a kept import is the user's: it used to stay in
        # the import line (a leak that blocked the send); now it is aliased.
        res = self._obfuscate(
            "import android.view.View as view\n\nfun f(view: View) { println(view) }\n"
        )
        code = res.doc.blocks[0].code
        self.assertIn("import android.view.View as prop", code)
        self.assertNotIn("as view", code)
        self.assertEqual(res.report.errors, [])

    def test_name_that_survives_outside_the_import_is_still_a_leak(self):
        original = InputDoc(
            prompt="",
            blocks=[Block("Screen.kt", "import android.view.View\nfun f(view: View) {}\n")],
        )
        mapping = Mapping()
        mapping.ensure_symbol("view", "prop")
        leaked = InputDoc(
            prompt="",
            blocks=[Block("Cls1.kt", "import android.view.View\nfun fn1(view: View) {}\n")],
        )
        report = Report()
        scan_leaks(original, leaked, mapping, Allowlist.load_default(active_units=KOTLIN_UNITS), report)
        self.assertTrue(any("leak" in error for error in report.errors))

    def test_name_in_the_prompt_is_still_a_leak(self):
        original = InputDoc(
            prompt="", blocks=[Block("Screen.kt", "import android.view.View\nfun f(view: View) {}\n")]
        )
        mapping = Mapping()
        mapping.ensure_symbol("view", "prop")
        leaked = InputDoc(
            prompt="review view here",
            blocks=[Block("Cls1.kt", "import android.view.View\nfun fn1(prop1: View) {}\n")],
        )
        report = Report()
        scan_leaks(original, leaked, mapping, Allowlist.load_default(active_units=KOTLIN_UNITS), report)
        self.assertTrue(any("leak" in error for error in report.errors))


if __name__ == "__main__":
    unittest.main()
