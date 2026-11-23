"""Tests de mapping.py (08 B, items 7, 8 y 9)."""

from __future__ import annotations

import json
import unittest

from ofuscador.mapping import Mapping


class TestEnsureSymbol(unittest.TestCase):
    """Item 7 de 08 B: idempotencia, contadores y reserve."""

    def test_mismo_nombre_mismo_alias(self) -> None:
        mapping = Mapping()
        first = mapping.ensure_symbol("LibroRepository", "Cls")
        second = mapping.ensure_symbol("LibroRepository", "Cls")
        self.assertEqual(first, second)

    def test_contadores_empiezan_en_1(self) -> None:
        mapping = Mapping()
        self.assertEqual(mapping.ensure_symbol("A", "Cls"), "Cls1")
        self.assertEqual(mapping.ensure_symbol("B", "Cls"), "Cls2")
        self.assertEqual(mapping.ensure_symbol("f", "fn"), "fn1")
        self.assertEqual(mapping.ensure_symbol("p", "prop"), "prop1")
        self.assertEqual(mapping.ensure_symbol("MAX", "CONST"), "CONST_1")
        self.assertEqual(mapping.ensure_symbol("com", "pkg"), "pkg1")

    def test_const_formato(self) -> None:
        mapping = Mapping()
        self.assertEqual(mapping.ensure_symbol("MAX", "CONST"), "CONST_1")
        self.assertEqual(mapping.ensure_symbol("MIN", "CONST"), "CONST_2")

    def test_ensure_string_idempotente(self) -> None:
        mapping = Mapping()
        first = mapping.ensure_string('"hola"')
        second = mapping.ensure_string('"hola"')
        self.assertEqual(first, second)
        self.assertEqual(first, "STR_1")

    def test_ensure_term_idempotente(self) -> None:
        mapping = mapping = Mapping()
        first = mapping.ensure_term("Banamex")
        second = mapping.ensure_term("Banamex")
        self.assertEqual(first, second)
        self.assertEqual(first, "TERM_1")

    def test_ensure_file_idempotente(self) -> None:
        mapping = Mapping()
        first = mapping.ensure_file("LibroRepository.kt", "Cls1.kt")
        second = mapping.ensure_file("LibroRepository.kt", "Cls1.kt")
        self.assertEqual(first, second)
        self.assertEqual(mapping.files["LibroRepository.kt"], "Cls1.kt")

    def test_reserve_salta_alias(self) -> None:
        mapping = Mapping()
        mapping.reserve({"fn1"})
        self.assertEqual(mapping.ensure_symbol("x", "fn"), "fn2")

    def test_reserve_no_afecta_otros_prefijos(self) -> None:
        mapping = Mapping()
        mapping.reserve({"fn1"})
        self.assertEqual(mapping.ensure_symbol("A", "Cls"), "Cls1")


class TestBackticks(unittest.TestCase):
    """Item 9 de 08 B: nombre con espacios entre backticks."""

    def test_nombre_con_espacios(self) -> None:
        mapping = Mapping()
        alias = mapping.ensure_symbol("`devuelve vacio`", "fn")
        self.assertEqual(alias, "fn1")
        self.assertEqual(mapping.original_of("fn1"), "devuelve vacio")

    def test_clave_sin_backticks(self) -> None:
        mapping = Mapping()
        mapping.ensure_symbol("`foo`", "fn")
        # El mismo nombre sin backticks reutiliza el alias.
        self.assertEqual(mapping.ensure_symbol("foo", "fn"), "fn1")


class TestJsonRoundtrip(unittest.TestCase):
    """Item 8 de 08 B: to_json / from_json sin perdida."""

    def test_ida_y_vuelta(self) -> None:
        mapping = Mapping()
        mapping.ensure_symbol("LibroRepository", "Cls")
        mapping.ensure_symbol("buscar", "fn")
        mapping.ensure_symbol("MAX", "CONST")
        mapping.ensure_string('"hola"')
        mapping.ensure_term("Banamex")
        mapping.ensure_file("LibroRepository.kt", "Cls1.kt")

        restored = Mapping.from_json(mapping.to_json())
        self.assertEqual(restored.alias_of("LibroRepository"), "Cls1")
        self.assertEqual(restored.symbols["buscar"]["kind"], "fn")
        self.assertEqual(restored.string_of("STR_1"), '"hola"')
        self.assertEqual(restored.term_of("TERM_1"), "Banamex")
        self.assertEqual(restored.files["LibroRepository.kt"], "Cls1.kt")

    def test_contadores_continuan(self) -> None:
        mapping = Mapping()
        mapping.ensure_symbol("A", "Cls")
        mapping.ensure_symbol("B", "Cls")
        restored = Mapping.from_json(mapping.to_json())
        # El siguiente alias Cls es Cls3.
        self.assertEqual(restored.ensure_symbol("C", "Cls"), "Cls3")

    def test_json_tiene_version(self) -> None:
        mapping = Mapping()
        data = json.loads(mapping.to_json())
        self.assertEqual(data["version"], 1)
        self.assertIn("counters", data)
        self.assertIn("symbols", data)


if __name__ == "__main__":
    unittest.main()
