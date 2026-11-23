"""Tests del lexer y la clasificacion de Swift (etapa 9)."""

from __future__ import annotations

import random
import unittest
from pathlib import Path

from ofuscador.lenguajes.swift_lexer import tokenize
from ofuscador.lenguajes.swift_symbols import scan_symbols
from ofuscador.lexer import (
    TOKEN_COMMENT,
    TOKEN_IDENT,
    TOKEN_NUMBER,
    TOKEN_PUNCT,
    TOKEN_STRING,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
RANDOM_ALPHABET = [
    "a", "Z", "_", "0", "1", '"', "'", "`", "$", "{", "}", "(", ")",
    "/", "*", "\\", ".", ":", "@", "#", "\n", "\r", "\t", " ", '"""',
    "\\(", "#\"", "\"#", "0x", "p",
]


def texts(source):
    return [(t.type, t.text) for t in tokenize(source) if t.type != "WS"]


class SinPerdida(unittest.TestCase):
    """La concatenacion de tokens reproduce la entrada exacta."""

    def test_fixtures(self):
        fixtures = sorted(FIXTURES_DIR.glob("*.swift"))
        self.assertGreaterEqual(len(fixtures), 2)
        for path in fixtures:
            with self.subTest(fixture=path.name):
                source = path.read_text(encoding="utf-8")
                self.assertEqual("".join(t.text for t in tokenize(source)), source)

    def test_200_cadenas_aleatorias(self):
        generator = random.Random(20261120)
        for index in range(200):
            source = "".join(
                generator.choice(RANDOM_ALPHABET)
                for _ in range(generator.randint(0, 60))
            )
            with self.subTest(index=index):
                tokens = tokenize(source)
                self.assertEqual("".join(t.text for t in tokens), source)

    def test_entradas_raras(self):
        for source in ["", '"', '"""', "#", '#"', '##"""', "\\(", '"\\(', "/*", "0x", "`"]:
            with self.subTest(source=source):
                self.assertEqual("".join(t.text for t in tokenize(source)), source)


class Comentarios(unittest.TestCase):
    def test_linea_sin_salto(self):
        self.assertEqual(texts("x // nota\ny")[1], (TOKEN_COMMENT, "// nota"))

    def test_bloque_anidado(self):
        source = "/* a /* b */ c */x"
        self.assertEqual(texts(source)[0], (TOKEN_COMMENT, "/* a /* b */ c */"))
        self.assertEqual(texts(source)[1], (TOKEN_IDENT, "x"))


class Strings(unittest.TestCase):
    def test_interpolacion_con_comillas_anidadas(self):
        source = '"Hola \\(nombre ?? "anonimo") (\\(n))" + x'
        self.assertEqual(texts(source)[0], (TOKEN_STRING, source[: source.index(" + x")]))

    def test_no_cruza_salto_de_linea(self):
        self.assertEqual(texts('"abc\nx')[0], (TOKEN_STRING, '"abc'))

    def test_multilinea(self):
        source = 'let t = """\nlinea "uno"\n\\(a)\n"""\nx'
        self.assertIn((TOKEN_STRING, '"""\nlinea "uno"\n\\(a)\n"""'), texts(source))

    def test_raw_con_comillas_y_barras(self):
        source = 'let r = #"^\\d+ "x" $"#; y'
        self.assertIn((TOKEN_STRING, '#"^\\d+ "x" $"#'), texts(source))

    def test_raw_doble_y_multilinea(self):
        source = 'a ##"""\n"# dentro\n"""## b'
        self.assertEqual(texts(source)[1], (TOKEN_STRING, '##"""\n"# dentro\n"""##'))

    def test_raw_interpolacion(self):
        source = '#"v: \\#(x + ")")"#'
        self.assertEqual(texts(source), [(TOKEN_STRING, source)])

    def test_comilla_simple_es_punct(self):
        self.assertEqual(texts("'a'")[0], (TOKEN_PUNCT, "'"))


class Otros(unittest.TestCase):
    def test_directiva_y_atributo(self):
        self.assertEqual(
            texts("#if DEBUG @objc"),
            [(TOKEN_PUNCT, "#"), (TOKEN_IDENT, "if"), (TOKEN_IDENT, "DEBUG"),
             (TOKEN_PUNCT, "@"), (TOKEN_IDENT, "objc")],
        )

    def test_backticks(self):
        self.assertEqual(texts("var `default` = 1")[1], (TOKEN_IDENT, "`default`"))

    def test_numeros(self):
        for source in ("0x1F", "0b1010", "0o17", "1_000", "2.5e3", "0x1.8p3"):
            with self.subTest(source=source):
                self.assertEqual(texts(source), [(TOKEN_NUMBER, source)])

    def test_hex_seguido_de_propiedad(self):
        self.assertEqual(texts("0xFF.description")[0], (TOKEN_NUMBER, "0xFF"))

    def test_rango(self):
        self.assertEqual(texts("1..<5")[0], (TOKEN_NUMBER, "1"))

    def test_shorthand_de_closure(self):
        self.assertEqual(texts("$0"), [(TOKEN_PUNCT, "$"), (TOKEN_NUMBER, "0")])


def kinds(source):
    return {name: entry[1] for name, entry in scan_symbols(tokenize(source)).items()}


def entry(source, name):
    return scan_symbols(tokenize(source))[name]


class Clasificacion(unittest.TestCase):
    def test_tipos(self):
        source = (
            "class A {}\nstruct B {}\nenum C {}\nprotocol D {}\n"
            "typealias E = Int\nactor F {}"
        )
        for name in "ABCDEF":
            with self.subTest(name=name):
                self.assertEqual(entry(source, name), (4, "Cls"))

    def test_extension_no_es_declaracion(self):
        self.assertEqual(entry("extension Libro {}", "Libro"), (2, "Cls"))

    def test_func(self):
        self.assertEqual(entry("func buscarLibro<T>(x: T) {}", "buscarLibro"), (4, "fn"))

    def test_class_func_no_declara_func(self):
        self.assertEqual(entry("class func crear() {}", "crear"), (4, "fn"))
        self.assertEqual(entry("class func crear() {}", "func")[0], 1)

    def test_let_var(self):
        self.assertEqual(entry("let titulo = 1", "titulo"), (3, "prop"))
        self.assertEqual(entry("var paginas = 1", "paginas"), (3, "prop"))
        self.assertEqual(entry("if let libro = x {}", "libro"), (3, "prop"))

    def test_static_let_constante(self):
        self.assertEqual(entry("static let MAX_LIBROS = 5", "MAX_LIBROS"), (3, "CONST"))
        self.assertEqual(entry("static let compartido = 5", "compartido"), (3, "prop"))
        self.assertEqual(entry("let MAX_LIBROS = 5", "MAX_LIBROS"), (3, "prop"))

    def test_case_de_enum(self):
        source = "enum E {\n case disponible, prestado(dias: Int), perdido\n case RESERVADO\n}"
        found = kinds(source)
        self.assertEqual(found["disponible"], "prop")
        self.assertEqual(found["prestado"], "prop")
        self.assertEqual(found["perdido"], "prop")
        self.assertEqual(found["RESERVADO"], "CONST")
        self.assertEqual(entry(source, "perdido")[0], 3)

    def test_destructuracion(self):
        source = "let (datos, respuesta) = x"
        self.assertEqual(entry(source, "datos"), (3, "prop"))
        self.assertEqual(entry(source, "respuesta"), (3, "prop"))

    def test_llamadas(self):
        found = kinds("let a = Libro(x)\nlet b = cargar(x)")
        self.assertEqual(found["Libro"], "Cls")
        self.assertEqual(found["cargar"], "fn")

    def test_import(self):
        self.assertEqual(entry("import LibreriaKit", "LibreriaKit"), (0, "pkg"))
        self.assertEqual(entry("import struct LibreriaKit.Estante", "LibreriaKit"), (0, "pkg"))
        self.assertEqual(entry("import struct LibreriaKit.Estante", "Estante"), (1, "Cls"))

    def test_init_no_es_nombre(self):
        self.assertEqual(entry("init(titulo: String) {}", "titulo")[1], "prop")

    def test_nunca_lanza(self):
        self.assertIsInstance(scan_symbols(tokenize("case , ) let ( func")), dict)


if __name__ == "__main__":
    unittest.main()
