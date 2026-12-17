"""Tests for transform_prose (the cases that apply only to prose)."""

from __future__ import annotations

import unittest

from codeveil.core.allowlist import Allowlist
from codeveil.core.mapping import Mapping
from codeveil.core.textproc import Options, Report, transform_prose

# The tests check the Kotlin lists: there is no default language.
KOTLIN_UNITS = ("kotlin",)


def build_allowlist(terms=()):
    """Allowlist with the repo base lists and the given terms."""
    return Allowlist.load_default(active_units=KOTLIN_UNITS, terms=terms)


def build_mapping():
    """Map with the symbols of the fictional books fixture."""
    mapping = Mapping()
    mapping.ensure_symbol("BookRepository", "Cls")
    mapping.ensure_symbol("BookApi", "Cls")
    mapping.ensure_symbol("searchBooks", "fn")
    mapping.ensure_symbol("search", "fn")
    mapping.ensure_symbol("price", "prop")
    return mapping


class TestPromptWords(unittest.TestCase):
    """Prompt rules."""

    def setUp(self):
        self.mapping = build_mapping()
        self.allowlist = Allowlist.load_default(active_units=KOTLIN_UNITS)
        self.report = Report()
        self.options = Options()

    def test_word_in_backticks_is_replaced(self):
        result = transform_prose(
            "review `searchBooks`", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertEqual(result, "review `fn1`")

    def test_camelcase_without_backticks_is_replaced(self):
        result = transform_prose(
            "searchBooks calls the api", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertEqual(result, "fn1 calls the api")

    def test_common_word_in_map_without_backticks_is_left(self):
        result = transform_prose(
            "the price of the field", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertEqual(result, "the price of the field")
        self.assertIn("price", self.report.plain_words_matching)

    def test_word_in_map_followed_by_parenthesis_is_replaced(self):
        result = transform_prose(
            "when search( fails", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertEqual(result, "when fn2( fails")

    def test_new_camelcase_goes_to_the_map(self):
        result = transform_prose(
            "we must validateQuota first", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertNotEqual(result, "we must validateQuota first")
        self.assertIn("validateQuota", self.report.new_in_prompt)
        self.assertIsNotNone(self.mapping.alias_of("validateQuota"))

    def test_api_is_not_treated_as_an_identifier(self):
        result = transform_prose(
            "the API responds", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertEqual(result, "the API responds")
        self.assertEqual(self.report.new_in_prompt, [])
        self.assertIsNone(self.mapping.alias_of("API"))

    def test_backticks_are_kept(self):
        result = transform_prose(
            "`BookRepository` and `BookApi`", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertEqual(result, "`Cls1` and `Cls2`")

    def test_existing_alias_is_not_reprocessed(self):
        result = transform_prose(
            "Cls1 uses fn1 and STR_1", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertEqual(result, "Cls1 uses fn1 and STR_1")

    def test_word_in_map_in_backticks_without_shape_is_replaced(self):
        result = transform_prose(
            "the `price` of the parameter", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertEqual(result, "the `prop1` of the parameter")

    def test_new_long_word_in_backticks_is_added(self):
        result = transform_prose(
            "add `locale` to the method", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertNotIn("locale", result)
        self.assertIn("locale", self.report.new_in_prompt)
        self.assertIsNotNone(self.mapping.alias_of("locale"))

    def test_short_word_in_backticks_is_left(self):
        result = transform_prose(
            "use `id` as a field", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertIn("`id`", result)
        self.assertEqual(self.report.new_in_prompt, [])


class TestTerms(unittest.TestCase):
    """Sensitive terms in the prompt."""

    def setUp(self):
        self.mapping = Mapping()
        self.options = Options()

    def test_term_in_prompt_with_different_case(self):
        allowlist = Allowlist.load_default(active_units=KOTLIN_UNITS, terms=("shop",))
        report = Report()
        result = transform_prose(
            "the Shop and the SHOP sell", self.mapping, allowlist,
            self.options, report,
        )
        self.assertEqual(result, "the TERM_1 and the TERM_1 sell")
        self.assertEqual(self.mapping.terms.get("shop"), "TERM_1")

    def test_short_term_gives_a_clear_error(self):
        allowlist = Allowlist.load_default(active_units=KOTLIN_UNITS, terms=("ab",))
        report = Report()
        result = transform_prose(
            "text with ab inside", self.mapping, allowlist,
            self.options, report,
        )
        self.assertEqual(result, "text with ab inside")
        self.assertEqual(len(report.errors), 1)
        self.assertIn("length 2", report.errors[0])

    def test_term_with_alias_shape_gives_an_error(self):
        allowlist = Allowlist.load_default(active_units=KOTLIN_UNITS, terms=("Cls1",))
        report = Report()
        result = transform_prose(
            "mentions Cls1 in the text", self.mapping, allowlist,
            self.options, report,
        )
        self.assertEqual(result, "mentions Cls1 in the text")
        self.assertEqual(len(report.errors), 1)

    def test_longest_term_wins(self):
        allowlist = Allowlist.load_default(active_units=KOTLIN_UNITS, terms=("shop", "shop pets"))
        report = Report()
        result = transform_prose(
            "visit Shop Pets today", self.mapping, allowlist,
            self.options, report,
        )
        self.assertIn("TERM_2", result)
        self.assertNotIn("TERM_1", result)

    def test_error_does_not_quote_the_term(self):
        allowlist = Allowlist.load_default(active_units=KOTLIN_UNITS, terms=("xy",))
        report = Report()
        transform_prose("hello", self.mapping, allowlist, self.options, report)
        for message in report.errors:
            self.assertNotIn("xy", message)


class TestCapitalInMap(unittest.TestCase):
    """A map word that starts with a capital is replaced."""

    def setUp(self):
        self.mapping = Mapping()
        self.mapping.ensure_symbol("Payment", "Cls")
        self.mapping.ensure_symbol("amount", "prop")
        self.allowlist = Allowlist.load_default(active_units=KOTLIN_UNITS)
        self.options = Options()

    def test_simple_pascal_in_map_is_replaced(self):
        report = Report()
        result = transform_prose(
            "Review Payment first", self.mapping, self.allowlist,
            self.options, report,
        )
        self.assertEqual(result, "Review Cls1 first")
        self.assertEqual(report.plain_words_matching, [])

    def test_pascal_at_the_start_and_with_punctuation(self):
        report = Report()
        result = transform_prose(
            "Payment. (Payment), Payment!", self.mapping, self.allowlist,
            self.options, report,
        )
        self.assertEqual(result, "Cls1. (Cls1), Cls1!")

    def test_lowercase_in_map_is_left_with_a_warning(self):
        report = Report()
        result = transform_prose(
            "the amount of the Payment", self.mapping, self.allowlist,
            self.options, report,
        )
        self.assertEqual(result, "the amount of the Cls1")
        self.assertEqual(report.plain_words_matching, ["amount"])

    def test_capital_outside_the_map_is_left(self):
        report = Report()
        result = transform_prose(
            "Please review Payment", self.mapping, self.allowlist,
            self.options, report,
        )
        self.assertEqual(result, "Please review Cls1")
        self.assertEqual(report.new_in_prompt, [])
        self.assertIsNone(self.mapping.alias_of("Please"))

    def test_allowlist_has_priority(self):
        # Even if it were in the map, a word that keeps() leaves is left.
        self.mapping.ensure_symbol("String", "Cls")
        report = Report()
        result = transform_prose(
            "use String here", self.mapping, self.allowlist,
            self.options, report,
        )
        self.assertEqual(result, "use String here")


class TestTermsBeforeWords(unittest.TestCase):
    """Sensitive terms are applied before the word pass."""

    def setUp(self):
        self.mapping = Mapping()
        self.options = Options()

    def test_camelcase_term_goes_to_term(self):
        allowlist = Allowlist.load_default(active_units=KOTLIN_UNITS, terms=("AcmeBank", "SPEI"))
        report = Report()
        self.mapping.ensure_term("AcmeBank")
        self.mapping.ensure_term("SPEI")
        result = transform_prose(
            "Problem in AcmeBank with SPEI", self.mapping, allowlist,
            self.options, report,
        )
        self.assertEqual(result, "Problem in TERM_1 with TERM_2")
        self.assertEqual(report.new_in_prompt, [])
        self.assertEqual(self.mapping.symbols, {})

    def test_term_in_backticks(self):
        allowlist = Allowlist.load_default(active_units=KOTLIN_UNITS, terms=("AcmeBank",))
        report = Report()
        result = transform_prose(
            "review `AcmeBank` and acmebank", self.mapping, allowlist,
            self.options, report,
        )
        self.assertEqual(result, "review `TERM_1` and TERM_1")
        self.assertEqual(report.new_in_prompt, [])

    def test_identifier_containing_a_term_is_obfuscated(self):
        allowlist = Allowlist.load_default(active_units=KOTLIN_UNITS, terms=("AcmeBank",))
        self.mapping.ensure_term("AcmeBank")
        self.mapping.ensure_symbol("AcmeBankClient", "Cls")
        report = Report()
        result = transform_prose(
            "AcmeBankClient calls AcmeBank", self.mapping, allowlist,
            self.options, report,
        )
        self.assertEqual(result, "Cls1 calls TERM_1")

    def test_term_that_matches_a_map_symbol(self):
        allowlist = Allowlist.load_default(active_units=KOTLIN_UNITS, terms=("Payment",))
        self.mapping.ensure_term("Payment")
        self.mapping.ensure_symbol("Payment", "Cls")
        report = Report()
        result = transform_prose(
            "review Payment", self.mapping, allowlist, self.options, report,
        )
        self.assertEqual(result, "review TERM_1")


class TestNewInProse(unittest.TestCase):
    """NEW_ in the prompt stays as it is."""

    def setUp(self):
        self.mapping = Mapping()
        self.allowlist = Allowlist.load_default(active_units=KOTLIN_UNITS)
        self.options = Options()

    def test_new_in_prompt_stays_the_same(self):
        report = Report()
        result = transform_prose(
            "add NEW_validateAmount to the flow", self.mapping, self.allowlist,
            self.options, report,
        )
        self.assertEqual(result, "add NEW_validateAmount to the flow")
        self.assertEqual(report.new_in_prompt, [])
        self.assertIsNone(self.mapping.alias_of("NEW_validateAmount"))


class TestRobustness(unittest.TestCase):
    """Odd inputs: never an exception, deterministic output."""

    def setUp(self):
        self.mapping = Mapping()
        self.allowlist = Allowlist.load_default(active_units=KOTLIN_UNITS)
        self.options = Options()

    def test_empty_text(self):
        report = Report()
        self.assertEqual(
            transform_prose("", self.mapping, self.allowlist, self.options, report),
            "",
        )

    def test_only_odd_backticks(self):
        report = Report()
        result = transform_prose(
            "loose backtick `here", self.mapping, self.allowlist,
            self.options, report,
        )
        self.assertEqual(result, "loose backtick `here")

    def test_normalizes_line_breaks(self):
        report = Report()
        result = transform_prose(
            "line one\r\nline two", self.mapping, self.allowlist,
            self.options, report,
        )
        self.assertEqual(result, "line one\nline two")

    def test_determinism(self):
        text = "searchBooks and validateQuota over `BookRepository`"
        outputs = set()
        for _ in range(3):
            mapping = build_mapping()
            report = Report()
            outputs.add(
                transform_prose(text, mapping, self.allowlist, self.options, report)
            )
        self.assertEqual(len(outputs), 1)


if __name__ == "__main__":
    unittest.main()
