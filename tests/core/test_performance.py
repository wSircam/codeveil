"""Tests of the performance optimizations (restore, report, leak scan).

Each optimization must give exactly the same result as the simple
version. Here the edge cases are fixed (alias that is a prefix of
another, NEW_, empty, backticks, non-ASCII, a map that changes) and
results are compared against literal copies of the original algorithms
on random inputs with a fixed seed. Fictional domain: a pet shop.
"""

from __future__ import annotations

import os
import random
import re
import types
import time
import unittest

from codeveil import languages
from codeveil.core import report as report_mod
from codeveil.core.mapping import Mapping
from codeveil.core.obfuscate import Block, InputDoc, obfuscate
from codeveil.core.report import check_roundtrip, original_names, scan_leaks
from codeveil.core.restore import (
    _alias_tables,
    _by_lower,
    _embedded_alias,
    restore_code,
    restore_prose,
)
from codeveil.core.textproc import Options, Report

# There is no default language: the Kotlin lexer is named explicitly.
KOTLIN = languages.by_id("kotlin")


def embedded_original(name: str, by_lower: dict):
    """Literal copy of the previous _embedded_alias algorithm."""
    for lowered in sorted(by_lower, key=lambda item: (-len(item), item)):
        for match in re.finditer(re.escape(lowered), name, re.IGNORECASE):
            start, end = match.start(), match.end()
            if end < len(name) and name[end].isdigit():
                continue
            if start == 0 and end == len(name):
                continue
            alias, original = by_lower[lowered]
            return alias, original, start, end
    return None


def alias_map(*fn_names, **others) -> Mapping:
    """Map with functions fn1.. in the given order and optional extras."""
    mapping = Mapping()
    for name in fn_names:
        mapping.ensure_symbol(name, "fn")
    for name in others.get("classes", ()):
        mapping.ensure_symbol(name, "Cls")
    for term in others.get("terms", ()):
        mapping.ensure_term(term)
    return mapping


def lowercase_table(mapping: Mapping) -> dict:
    symbols, terms, _ = _alias_tables(mapping)
    return _by_lower(symbols, terms)


class TestAliasPrefixOfAnother(unittest.TestCase):
    """fn1 vs fn10 vs fn1x: the longest alias wins and does not bite digits."""

    def setUp(self):
        names = ["f%d" % n + "Outer" for n in range(1, 12)]
        self.mapping = alias_map(*names)  # fn1 .. fn11

    def suggestion(self, text):
        result = restore_code("val %s = 1" % text, self.mapping, KOTLIN)
        return [(s["token"], s["suggestion"]) for s in result.suspicious]

    def test_exact_alias_is_restored(self):
        self.assertEqual(restore_code("fn1", self.mapping, KOTLIN).text, "f1Outer")
        self.assertEqual(restore_code("fn10", self.mapping, KOTLIN).text, "f10Outer")

    def test_does_not_bite_inside_a_longer_number(self):
        self.assertEqual(self.suggestion("fn100"), [])
        self.assertEqual(self.suggestion("xfn100"), [])

    def test_non_digit_suffix(self):
        self.assertEqual(self.suggestion("fn1x"), [("fn1x", "f1Outerx")])
        self.assertEqual(self.suggestion("fn10x"), [("fn10x", "f10Outerx")])

    def test_prefix_and_uppercase(self):
        self.assertEqual(self.suggestion("myFn10"), [("myFn10", "myf10Outer")])
        self.assertEqual(self.suggestion("FN1X"), [("FN1X", "f1OuterX")])

    def test_the_longest_wins_even_if_it_comes_later(self):
        suggested = self.suggestion("fn1_fn10x")
        self.assertEqual(suggested, [("fn1_fn10x", "fn1_f10Outerx")])

    def test_prose_same_as_code(self):
        result = restore_prose("review fn1x and fn100 and fn10", self.mapping)
        tokens = [(s["token"], s["suggestion"]) for s in result.suspicious]
        self.assertEqual(tokens, [("fn1x", "f1Outerx")])
        self.assertEqual(result.text, "review fn1x and fn100 and f10Outer")


class TestEmbeddedNew(unittest.TestCase):
    """NEW_ at the start is a new name; NEW_ in the middle is not."""

    def setUp(self):
        self.mapping = alias_map("alpha", "beta")

    def test_new_with_alias_inside_is_not_suspicious(self):
        result = restore_code("val NEW_fn1 = NEW_fn1x", self.mapping, KOTLIN)
        self.assertEqual(result.new_names, {"NEW_fn1": 1, "NEW_fn1x": 1})
        self.assertEqual(result.suspicious, [])
        self.assertEqual(result.text, "val NEW_fn1 = NEW_fn1x")

    def test_new_in_the_middle_is_suspicious(self):
        result = restore_code("val xNEW_fn1 = 1", self.mapping, KOTLIN)
        self.assertEqual(result.new_names, {})
        self.assertEqual(
            [(s["token"], s["suggestion"]) for s in result.suspicious],
            [("xNEW_fn1", "xNEW_alpha")],
        )

    def test_new_in_prose(self):
        result = restore_prose("NEW_fn2 and my_NEW_fn2", self.mapping)
        self.assertEqual(result.new_names, {"NEW_fn2": 1})
        self.assertEqual(len(result.suspicious), 1)


class TestEmptyAndEmptyMap(unittest.TestCase):
    """Empty text, empty map and map without symbol aliases."""

    def test_empty_text(self):
        for function in (restore_code, restore_prose):
            result = function("", alias_map("alpha"))
            self.assertEqual(result.text, "")
            self.assertEqual(result.suspicious, [])

    def test_empty_map_suggests_nothing(self):
        result = restore_code("val fn1x = Cls2Impl(STR_1, fn1)", Mapping(), KOTLIN)
        self.assertEqual(result.suspicious, [])
        self.assertEqual(result.unknown_aliases, ["STR_1", "fn1"])
        self.assertEqual(result.text, "val fn1x = Cls2Impl(STR_1, fn1)")

    def test_empty_map_prose(self):
        result = restore_prose("hello fn1x and Cls1", Mapping())
        self.assertEqual(result.suspicious, [])
        self.assertEqual(result.unknown_aliases, ["Cls1"])

    def test_check_roundtrip_with_empty_map(self):
        self.assertIsNone(check_roundtrip("val a = 1", "val a = 1", Mapping(), KOTLIN))
        self.assertIsNone(check_roundtrip("", "", Mapping(), KOTLIN))


class TestBackticks(unittest.TestCase):
    """Names with backticks: they are restored, quoted and searched the same."""

    def setUp(self):
        self.mapping = alias_map("name with space", "other name")

    def test_alias_restored_with_backticks(self):
        result = restore_code("fun fn1() = fn2", self.mapping, KOTLIN)
        self.assertEqual(result.text, "fun `name with space`() = `other name`")

    def test_alias_with_backticks_in_the_text(self):
        result = restore_code("val `fn1` = `fn2x`", self.mapping, KOTLIN)
        self.assertEqual(result.text, "val `name with space` = `fn2x`")
        self.assertEqual(
            [(s["token"], s["suggestion"]) for s in result.suspicious],
            [("fn2x", "other namex")],
        )

    def test_empty_and_unclosed_backticks(self):
        result = restore_code("val `` = `fn1", self.mapping, KOTLIN)
        self.assertEqual(result.suspicious, [])

    def test_roundtrip_with_names_with_spaces(self):
        doc = InputDoc(
            prompt="",
            blocks=[Block("Demo.kt", "fun `find pet`() = `find pet`")],
        )
        result = obfuscate(doc, Options())
        failure = check_roundtrip(
            doc.blocks[0].code, result.doc.blocks[0].code, result.mapping
        , KOTLIN)
        self.assertIsNone(failure)


class TestMapChanges(unittest.TestCase):
    """The index is built from the content: a map that changes is noticed."""

    def test_new_alias_is_seen_in_the_next_call(self):
        mapping = alias_map("alpha")
        before = restore_code("val fn2x = 1", mapping, KOTLIN)
        self.assertEqual(before.suspicious, [])
        mapping.ensure_symbol("beta", "fn")
        after = restore_code("val fn2x = 1", mapping, KOTLIN)
        self.assertEqual(after.suspicious[0]["suggestion"], "betax")

    def test_two_maps_do_not_share_results(self):
        one = alias_map("alpha")
        other = alias_map("beta")
        self.assertEqual(restore_code("fn1x", one, KOTLIN).suspicious[0]["suggestion"], "alphax")
        self.assertEqual(restore_code("fn1x", other, KOTLIN).suspicious[0]["suggestion"], "betax")

    def test_embedded_term(self):
        mapping = alias_map("alpha", terms=["shop"])
        result = restore_code("val myTERM_1 = 1", mapping, KOTLIN)
        self.assertEqual(result.suspicious[0]["suggestion"], "myshop")


class TestNonAscii(unittest.TestCase):
    """Non-ASCII names use the slow path and give the same as before."""

    def test_unicode_identifier(self):
        mapping = alias_map("alpha")
        for name in ("fn1\u00f1", "\u00f1fn1", "fn1\u212a", "FN1\u00df"):
            expected = embedded_original(name, lowercase_table(mapping))
            self.assertEqual(_embedded_alias(name, lowercase_table(mapping)), expected)

    def test_non_ascii_alias_in_the_map(self):
        mapping = Mapping()
        mapping.symbols = {"alpha": {"alias": "fn\u00f11", "kind": "fn"}}
        table = lowercase_table(mapping)
        for name in ("xfn\u00f11y", "FN\u00d11z", "fn1", "fn\u00f11"):
            self.assertEqual(_embedded_alias(name, table), embedded_original(name, table))


class TestRandomEquivalence(unittest.TestCase):
    """_embedded_alias matches the original algorithm."""

    ALPHABET = "fnCls_prop19xX\u00f1TERMCONST"

    def names(self, rng, count):
        pieces = ["fn", "Cls", "prop", "CONST_", "pkg", "TERM_", "File", "x", "_", "7", "0"]
        for _ in range(count):
            if rng.random() < 0.7:
                yield "".join(rng.choice(pieces) + str(rng.randint(0, 25))
                              if rng.random() < 0.5 else rng.choice(pieces)
                              for _ in range(rng.randint(1, 4)))
            else:
                yield "".join(rng.choice(self.ALPHABET) for _ in range(rng.randint(1, 9)))

    def test_against_the_original(self):
        rng = random.Random(4242)
        mapping = alias_map(*["name%d" % n for n in range(14)],
                            classes=["Class%d" % n for n in range(12)],
                            terms=["alpha corp", "beta corp"])
        mapping.ensure_symbol("const one", "CONST")
        mapping.ensure_symbol("package one", "pkg")
        table = lowercase_table(mapping)
        for name in self.names(rng, 2500):
            self.assertEqual(
                _embedded_alias(name, table), embedded_original(name, table), name
            )

    def test_against_the_original_big_map(self):
        rng = random.Random(99)
        mapping = alias_map(*["n%d" % n for n in range(200)])
        table = lowercase_table(mapping)
        for name in self.names(rng, 400):
            self.assertEqual(
                _embedded_alias(name, table), embedded_original(name, table), name
            )


class TestReportWithoutRegex(unittest.TestCase):
    """_has_word matches the whole-word regex."""

    def test_against_regex(self):
        rng = random.Random(7)
        pieces = ["Foo", "bar", "_", "1", " ", ".", "-", "\u00f1", "`", "(", "x y"]
        for _ in range(3000):
            text = "".join(rng.choice(pieces) for _ in range(rng.randint(0, 12)))
            name = "".join(rng.choice(pieces) for _ in range(rng.randint(1, 5)))
            words = set(re.findall(r"\w+", text))
            expected = re.search(r"\b" + re.escape(name) + r"\b", text) is not None
            self.assertEqual(
                report_mod._has_word(name, words, text), expected, (name, text)
            )

    def test_fixed_cases(self):
        words = lambda t: set(re.findall(r"\w+", t))  # noqa: E731
        for name, text, expected in (
            ("name", "x_name name2 name.foo", True),
            ("name", "x_name name2 xname", False),
            ("ab", "abc", False),
            ("my name", "use my name here", True),
            ("my name", "use my names", False),
            ("\u00f1and\u00fa", "the \u00f1and\u00fa runs", True),
        ):
            self.assertEqual(
                report_mod._has_word(name, words(text), text), expected, name
            )


class TestNetworkLeaks(unittest.TestCase):
    """network_findings matches running the four regexes without shortcuts."""

    def simple(self, text):
        found = []
        if "://" in text:
            found.append(report_mod.MSG_URL)
        if report_mod.EMAIL_RE.search(text):
            found.append(report_mod.MSG_EMAIL)
        if report_mod.IPV4_RE.search(text):
            found.append(report_mod.MSG_IP)
        if report_mod.HOST_RE.search(text):
            found.append(report_mod.MSG_HOST)
        return found

    def test_fixed_cases(self):
        for text, expected in (
            ("", []),
            ("nothing here", []),
            ("see http://x.test", [report_mod.MSG_URL]),
            ("a@b.test", [report_mod.MSG_EMAIL]),
            ("a@b", []),
            ("ip 10.0.0.1 ok", [report_mod.MSG_IP]),
            ("shop.com and www.shop.mx", [report_mod.MSG_HOST]),
            ("shop.COM", []),
        ):
            self.assertEqual(report_mod.network_findings(text), expected, text)
            self.assertEqual(self.simple(text), expected, text)

    def test_against_simple_regexes(self):
        rng = random.Random(31)
        pieces = ["a", "Zz", "9", "0", ".", "@", "-", "_", "com", "mx", "net", "org",
                  "://", " ", "1.2.3.4", "x.y", "\n", "%", "+"]
        for _ in range(4000):
            text = "".join(rng.choice(pieces) for _ in range(rng.randint(0, 14)))
            self.assertEqual(report_mod.network_findings(text), self.simple(text), text)

    def test_long_run_is_not_quadratic(self):
        # Before: ~50 ms per regex over 30000 letters in a row.
        start = time.perf_counter()
        for _ in range(25):
            self.assertEqual(report_mod.network_findings("a" * 30000), [])
        self.assertLess(time.perf_counter() - start, 1.0)


class TestScanLeaksWithTokens(unittest.TestCase):
    """Passing the already computed tokens does not change the result."""

    def test_with_and_without_tokens(self):
        from codeveil import languages
        from codeveil.core.allowlist import Allowlist

        doc = InputDoc(
            prompt="review findPet",
            blocks=[
                Block("PetRepo.kt", "class PetRepo { fun findPet() = 1 }"),
                Block("Breed.swift", "struct Breed { var pedigree: Int }"),
            ],
            terms=["shop"],
        )
        result = obfuscate(doc, Options())
        allowlist = Allowlist.load_default(
            terms=("shop",), active_units=("kotlin", "swift")
        )
        tokens = [
            languages.by_filename(b.filename).tokenize(b.code) for b in doc.blocks
        ]
        # A text with a deliberate leak: the original travels in the prompt.
        leak = InputDoc(prompt="here PetRepo and pedigree", blocks=result.doc.blocks)
        reports = []
        for extra in ((), (tokens,)):
            report = Report()
            scan_leaks(doc, leak, result.mapping, allowlist, report, *extra)
            reports.append((report.errors, report.warnings))
        self.assertEqual(reports[0], reports[1])
        self.assertIn("leak: original name in the output", reports[0][0][0])
        self.assertEqual(
            original_names(doc, allowlist), original_names(doc, allowlist, tokens)
        )


class TestFolderScan(unittest.TestCase):
    """_scan_written_text: original name as a whole word = leak."""

    def scan(self, text, names=("findPet", "Breed")):
        from codeveil.chat.turns import _scan_written_text

        mapping = alias_map()
        for name in names:
            mapping.ensure_symbol(name, "fn")
        work = types.SimpleNamespace(
            terms=[], mapping=mapping, goal="look at findPet and Breed", turns=[]
        )
        report = Report()
        _scan_written_text(text, work, "", report, Report())
        return report.errors

    def test_whole_word_is_a_leak(self):
        self.assertEqual(len(self.scan("calls findPet(1)")), 1)
        self.assertEqual(len(self.scan("Breed.kt")), 1)

    def test_inside_another_word_is_not_a_leak(self):
        self.assertEqual(self.scan("xfindPet findPet2 Breed_x _Breed"), [])

    def test_without_the_name(self):
        self.assertEqual(self.scan("fn1 and Cls2"), [])


@unittest.skipUnless(os.environ.get("CODEVEIL_BENCH"), "benchmark: CODEVEIL_BENCH=1")
class TestBenchmark(unittest.TestCase):
    """Corpus of ~30 files / ~350 KB: it must take seconds, not minutes."""

    def test_big_corpus(self):
        from bench.bench_performance import measure

        data = measure(30, 350000, 900)
        print("benchmark:", data)
        self.assertLess(data["preview_turn_api"], 3.0)
        self.assertLess(data["check_roundtrip"], 3.0)


if __name__ == "__main__":
    unittest.main()
