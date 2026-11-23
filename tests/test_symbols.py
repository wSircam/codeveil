"""Tests de symbols.py (08 B, items 4, 5 y 6)."""

from __future__ import annotations

import os
import unittest

from ofuscador.lexer import tokenize
from ofuscador.symbols import merge_symbols, scan_symbols


def _fixture_path(name: str) -> str:
    return os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "fixtures",
        name,
    )


def _scan_file(name: str) -> dict:
    with open(_fixture_path(name), encoding="utf-8") as handle:
        return scan_symbols(tokenize(handle.read()))


class TestScanSymbolsFixture(unittest.TestCase):
    """Item 4 de 08 B: scan_symbols sobre mascotas.kt."""

    def setUp(self) -> None:
        self.symbols = _scan_file("mascotas.kt")

    def test_clase(self) -> None:
        self.assertEqual(self.symbols["Mascota"], (4, "Cls"))

    def test_repositorio(self) -> None:
        self.assertEqual(self.symbols["MascotaRepository"], (4, "Cls"))

    def test_funcion_declarada(self) -> None:
        self.assertEqual(self.symbols["buscarMascotas"], (4, "fn"))

    def test_llamada_a_funcion(self) -> None:
        self.assertEqual(self.symbols["listar"], (2, "fn"))

    def test_propiedades(self) -> None:
        for name in ("nombre", "api", "url"):
            self.assertEqual(self.symbols[name], (3, "prop"), name)

    def test_constante(self) -> None:
        self.assertEqual(self.symbols["MAX_RESULTADOS"], (1, "CONST"))


class TestScanSymbolsCasosEspeciales(unittest.TestCase):
    """Item 5 de 08 B: casos especiales de la tabla de 04 C."""

    def test_class_reference_no_es_declaracion(self) -> None:
        symbols = scan_symbols(tokenize("val x = X::class"))
        # El lexer parte :: en dos PUNCT; class queda con prioridad de forma.
        self.assertEqual(symbols["class"], (1, "Cls"))

    def test_fun_interface(self) -> None:
        symbols = scan_symbols(tokenize("fun interface Foo { fun bar() }"))
        self.assertEqual(symbols["Foo"], (4, "Cls"))

    def test_fun_con_receptor(self) -> None:
        symbols = scan_symbols(tokenize("fun String.toFoo() = 1"))
        self.assertEqual(symbols["toFoo"], (4, "fn"))
        self.assertEqual(symbols["String"], (2, "Cls"))

    def test_destructuracion(self) -> None:
        symbols = scan_symbols(tokenize("val (a, b) = par"))
        self.assertEqual(symbols["a"], (3, "prop"))
        self.assertEqual(symbols["b"], (3, "prop"))

    def test_backticks(self) -> None:
        symbols = scan_symbols(tokenize("fun `nombre con espacios`() {}"))
        backticks = symbols["nombre con espacios"]
        self.assertEqual(backticks, (4, "fn"))


class TestScanSymbolsPrioridad(unittest.TestCase):
    """Item 6 de 08 B: la declaracion gana sobre la forma o la llamada."""

    def test_llamada_y_declaracion_fn(self) -> None:
        symbols = scan_symbols(tokenize("foo()\nfun foo() {}"))
        foo = symbols["foo"]
        self.assertEqual(foo, (4, "fn"))

    def test_forma_y_declaracion_cls(self) -> None:
        symbols = scan_symbols(tokenize("Foo()\nclass Foo"))
        foo = symbols["Foo"]
        self.assertEqual(foo, (4, "Cls"))

    def test_merge_conserva_mayor_prioridad(self) -> None:
        a = {"foo": (2, "fn")}
        b = {"foo": (4, "fn")}
        self.assertEqual(merge_symbols(a, b), {"foo": (4, "fn")})

    def test_merge_empate_gana_primero(self) -> None:
        a = {"foo": (4, "fn")}
        b = {"foo": (4, "Cls")}
        self.assertEqual(merge_symbols(a, b), {"foo": (4, "fn")})


if __name__ == "__main__":
    unittest.main()
