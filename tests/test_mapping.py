"""Tests for mapping.py."""

from __future__ import annotations

import json
import unittest

from codeveil.core.mapping import Mapping


class TestEnsureSymbol(unittest.TestCase):
    """Idempotence, counters and reserve."""

    def test_same_name_same_alias(self) -> None:
        mapping = Mapping()
        first = mapping.ensure_symbol("BookRepository", "Cls")
        second = mapping.ensure_symbol("BookRepository", "Cls")
        self.assertEqual(first, second)

    def test_counters_start_at_1(self) -> None:
        mapping = Mapping()
        self.assertEqual(mapping.ensure_symbol("A", "Cls"), "Cls1")
        self.assertEqual(mapping.ensure_symbol("B", "Cls"), "Cls2")
        self.assertEqual(mapping.ensure_symbol("f", "fn"), "fn1")
        self.assertEqual(mapping.ensure_symbol("p", "prop"), "prop1")
        self.assertEqual(mapping.ensure_symbol("MAX", "CONST"), "CONST_1")
        self.assertEqual(mapping.ensure_symbol("com", "pkg"), "pkg1")

    def test_const_format(self) -> None:
        mapping = Mapping()
        self.assertEqual(mapping.ensure_symbol("MAX", "CONST"), "CONST_1")
        self.assertEqual(mapping.ensure_symbol("MIN", "CONST"), "CONST_2")

    def test_ensure_string_idempotent(self) -> None:
        mapping = Mapping()
        first = mapping.ensure_string('"hello"')
        second = mapping.ensure_string('"hello"')
        self.assertEqual(first, second)
        self.assertEqual(first, "STR_1")

    def test_ensure_term_idempotent(self) -> None:
        mapping = Mapping()
        first = mapping.ensure_term("Banamex")
        second = mapping.ensure_term("Banamex")
        self.assertEqual(first, second)
        self.assertEqual(first, "TERM_1")

    def test_ensure_file_idempotent(self) -> None:
        mapping = Mapping()
        first = mapping.ensure_file("BookRepository.kt", "Cls1.kt")
        second = mapping.ensure_file("BookRepository.kt", "Cls1.kt")
        self.assertEqual(first, second)
        self.assertEqual(mapping.files["BookRepository.kt"], "Cls1.kt")

    def test_reserve_skips_alias(self) -> None:
        mapping = Mapping()
        mapping.reserve({"fn1"})
        self.assertEqual(mapping.ensure_symbol("x", "fn"), "fn2")

    def test_reserve_does_not_affect_other_prefixes(self) -> None:
        mapping = Mapping()
        mapping.reserve({"fn1"})
        self.assertEqual(mapping.ensure_symbol("A", "Cls"), "Cls1")


class TestBackticks(unittest.TestCase):
    """Name with spaces between backticks."""

    def test_name_with_spaces(self) -> None:
        mapping = Mapping()
        alias = mapping.ensure_symbol("`returns empty`", "fn")
        self.assertEqual(alias, "fn1")
        self.assertEqual(mapping.original_of("fn1"), "returns empty")

    def test_key_without_backticks(self) -> None:
        mapping = Mapping()
        mapping.ensure_symbol("`foo`", "fn")
        # The same name without backticks reuses the alias.
        self.assertEqual(mapping.ensure_symbol("foo", "fn"), "fn1")


class TestJsonRoundtrip(unittest.TestCase):
    """Lossless to_json / from_json."""

    def test_round_trip(self) -> None:
        mapping = Mapping()
        mapping.ensure_symbol("BookRepository", "Cls")
        mapping.ensure_symbol("search", "fn")
        mapping.ensure_symbol("MAX", "CONST")
        mapping.ensure_string('"hello"')
        mapping.ensure_term("Banamex")
        mapping.ensure_file("BookRepository.kt", "Cls1.kt")

        restored = Mapping.from_json(mapping.to_json())
        self.assertEqual(restored.alias_of("BookRepository"), "Cls1")
        self.assertEqual(restored.symbols["search"]["kind"], "fn")
        self.assertEqual(restored.string_of("STR_1"), '"hello"')
        self.assertEqual(restored.term_of("TERM_1"), "Banamex")
        self.assertEqual(restored.files["BookRepository.kt"], "Cls1.kt")

    def test_counters_continue(self) -> None:
        mapping = Mapping()
        mapping.ensure_symbol("A", "Cls")
        mapping.ensure_symbol("B", "Cls")
        restored = Mapping.from_json(mapping.to_json())
        # The next Cls alias is Cls3.
        self.assertEqual(restored.ensure_symbol("C", "Cls"), "Cls3")

    def test_json_has_version(self) -> None:
        mapping = Mapping()
        data = json.loads(mapping.to_json())
        self.assertEqual(data["version"], 1)
        self.assertIn("counters", data)
        self.assertIn("symbols", data)


if __name__ == "__main__":
    unittest.main()
