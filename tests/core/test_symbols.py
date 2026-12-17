"""Tests for symbols.py."""

from __future__ import annotations

import os
import unittest

from codeveil.core.lexer import tokenize
from codeveil.core.symbols import merge_symbols, scan_symbols
from repo_paths import TESTS_DIR


def _fixture_path(name: str) -> str:
    return os.path.join(
        TESTS_DIR,
        "fixtures",
        name,
    )


def _scan_file(name: str) -> dict:
    with open(_fixture_path(name), encoding="utf-8") as handle:
        return scan_symbols(tokenize(handle.read()))


class TestScanSymbolsFixture(unittest.TestCase):
    """scan_symbols over pets.kt."""

    def setUp(self) -> None:
        self.symbols = _scan_file("pets.kt")

    def test_class(self) -> None:
        self.assertEqual(self.symbols["Pet"], (4, "Cls"))

    def test_repository(self) -> None:
        self.assertEqual(self.symbols["PetRepository"], (4, "Cls"))

    def test_declared_function(self) -> None:
        self.assertEqual(self.symbols["searchPets"], (4, "fn"))

    def test_function_call(self) -> None:
        self.assertEqual(self.symbols["fetchAll"], (2, "fn"))

    def test_properties(self) -> None:
        for name in ("petName", "api", "url"):
            self.assertEqual(self.symbols[name], (3, "prop"), name)

    def test_constant(self) -> None:
        self.assertEqual(self.symbols["MAX_RESULTS"], (1, "CONST"))


class TestScanSymbolsSpecialCases(unittest.TestCase):
    """Special cases of the classification table."""

    def test_class_reference_is_not_a_declaration(self) -> None:
        symbols = scan_symbols(tokenize("val x = X::class"))
        # The lexer splits :: into two PUNCT; class keeps shape priority.
        self.assertEqual(symbols["class"], (1, "Cls"))

    def test_fun_interface(self) -> None:
        symbols = scan_symbols(tokenize("fun interface Foo { fun bar() }"))
        self.assertEqual(symbols["Foo"], (4, "Cls"))

    def test_fun_with_receiver(self) -> None:
        symbols = scan_symbols(tokenize("fun String.toFoo() = 1"))
        self.assertEqual(symbols["toFoo"], (4, "fn"))
        self.assertEqual(symbols["String"], (2, "Cls"))

    def test_destructuring(self) -> None:
        symbols = scan_symbols(tokenize("val (a, b) = pair"))
        self.assertEqual(symbols["a"], (3, "prop"))
        self.assertEqual(symbols["b"], (3, "prop"))

    def test_backticks(self) -> None:
        symbols = scan_symbols(tokenize("fun `name with spaces`() {}"))
        backticks = symbols["name with spaces"]
        self.assertEqual(backticks, (4, "fn"))


class TestScanSymbolsPriority(unittest.TestCase):
    """The declaration wins over the shape or the call."""

    def test_call_and_fn_declaration(self) -> None:
        symbols = scan_symbols(tokenize("foo()\nfun foo() {}"))
        foo = symbols["foo"]
        self.assertEqual(foo, (4, "fn"))

    def test_shape_and_cls_declaration(self) -> None:
        symbols = scan_symbols(tokenize("Foo()\nclass Foo"))
        foo = symbols["Foo"]
        self.assertEqual(foo, (4, "Cls"))

    def test_merge_keeps_higher_priority(self) -> None:
        a = {"foo": (2, "fn")}
        b = {"foo": (4, "fn")}
        self.assertEqual(merge_symbols(a, b), {"foo": (4, "fn")})

    def test_merge_tie_first_wins(self) -> None:
        a = {"foo": (4, "fn")}
        b = {"foo": (4, "Cls")}
        self.assertEqual(merge_symbols(a, b), {"foo": (4, "fn")})


if __name__ == "__main__":
    unittest.main()
