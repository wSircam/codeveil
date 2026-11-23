"""Tests de restore (08 E, parte de restauracion): ida y vuelta por
tokens, NEW_, alias desconocidos, compuestos sospechosos, STR_n,
nombres con espacios, codigo incompleto, espacio exacto y entradas
raras."""

from __future__ import annotations

import unittest

from ofuscador.lexer import tokenize
from ofuscador.mapping import Mapping
from ofuscador.obfuscate import Block, InputDoc, obfuscate
from ofuscador.restore import restore_code, restore_filename, restore_prose
from ofuscador.textproc import Options

TOKENS_IGNORADOS = ("WS", "COMMENT")


def build_doc():
    """Ejemplo dorado de 03 (4.2)."""
    return InputDoc(
        prompt=(
            "`buscarLibros` en LibroRepository llama a `LibroApi.buscar`. "
            "Quiero agregar un parametro idioma que viaje hasta la API."
        ),
        blocks=[
            Block(
                "LibroRepository.kt",
                "package com.tienda.libros\n"
                "\n"
                "import javax.inject.Inject\n"
                "\n"
                "class LibroRepository @Inject constructor(private val api: LibroApi) {\n"
                "    // obtiene libros del servidor\n"
                "    fun buscarLibros(titulo: String): List<Libro> {\n"
                '        println("hola buscando $titulo")\n'
                "        return api.buscar(titulo)\n"
                "    }\n"
                "}",
            ),
            Block(
                "LibroApi.kt",
                "package com.tienda.libros\n\n"
                "import retrofit2.http.GET\n"
                "import retrofit2.http.Query\n\n"
                "interface LibroApi {\n"
                '    @GET("libros/buscar")\n'
                '    fun buscar(@Query("titulo") titulo: String): List<Libro>\n'
                "}",
            ),
        ],
    )


def build_mapping():
    """Mapa con fn1..fn10, Cls1/Cls2, STR_1..3, TERM_1 y archivos."""
    mapping = Mapping()
    for index in range(1, 11):
        mapping.ensure_symbol("metodo%d" % index, "fn")
    mapping.ensure_symbol("LibroRepository", "Cls")
    mapping.ensure_symbol("LibroApi", "Cls")
    mapping.ensure_symbol("nombre con espacio", "prop")
    mapping.ensure_string('"hola mundo"')
    mapping.ensure_string('"""linea 1\nlinea 2"""')
    mapping.ensure_string('"total: $cantidad"')
    mapping.ensure_term("tienda")
    mapping.ensure_file("LibroRepository.kt", "Cls1.kt")
    mapping.ensure_file("LibroApi.kt", "Cls2.kt")
    mapping.ensure_file("build.gradle.kts", "File1.kts")
    return mapping


def tokens_sin_ruido(text):
    """Flujo (tipo, texto) sin WS ni COMMENT (08 E.3)."""
    return [
        (token.type, token.text)
        for token in tokenize(text)
        if token.type not in TOKENS_IGNORADOS
    ]


class TestIdaYVuelta(unittest.TestCase):
    """08 E.3: restore_code(obfuscate(x)) coincide por tokens."""

    def setUp(self):
        self.doc = build_doc()
        self.result = obfuscate(self.doc, Options())

    def test_bloques(self):
        for original, ofuscado in zip(self.doc.blocks, self.result.doc.blocks):
            restored = restore_code(ofuscado.code, self.result.mapping)
            self.assertEqual(
                tokens_sin_ruido(original.code),
                tokens_sin_ruido(restored.text),
                "bloque %s" % ofuscado.filename,
            )

    def test_prompt(self):
        restored = restore_prose(self.result.doc.prompt, self.result.mapping)
        self.assertEqual(restored.text, self.doc.prompt)


class TestNew(unittest.TestCase):
    """08 E.2: los NEW_ se listan y quedan tal cual."""

    def test_new_en_codigo(self):
        result = restore_code(
            "val NEW_idioma = NEW_idioma\nNEW_idioma()",
            build_mapping(),
        )
        self.assertEqual(result.new_names, {"NEW_idioma": 3})
        self.assertIn("NEW_idioma", result.text)
        self.assertEqual(result.unknown_aliases, [])

    def test_new_en_prosa(self):
        result = restore_prose("renombra NEW_idioma y NEW_otro", build_mapping())
        self.assertEqual(result.new_names, {"NEW_idioma": 1, "NEW_otro": 1})


class TestDesconocidos(unittest.TestCase):
    """08 E.4: alias desconocido va a unknown_aliases sin cambios."""

    def test_en_codigo(self):
        result = restore_code("val x = fn99(x)", build_mapping())
        self.assertEqual(result.text, "val x = fn99(x)")
        self.assertEqual(result.unknown_aliases, ["fn99"])

    def test_en_prosa(self):
        result = restore_prose("revisa fn99", build_mapping())
        self.assertEqual(result.unknown_aliases, ["fn99"])

    def test_str_desconocido(self):
        result = restore_code('val s = "STR_9"', build_mapping())
        self.assertEqual(result.text, 'val s = "STR_9"')
        self.assertEqual(result.unknown_aliases, ["STR_9"])


class TestCompuestos(unittest.TestCase):
    """08 E.5: compuestos sospechosos con sugerencia; fn1 vs fn10."""

    def test_sospechosos(self):
        result = restore_code("Cls2Impl getFn3 mockCls2", build_mapping())
        tokens = [entry["token"] for entry in result.suspicious]
        self.assertEqual(tokens, ["Cls2Impl", "getFn3", "mockCls2"])
        suggestions = {entry["token"]: entry["suggestion"] for entry in result.suspicious}
        self.assertEqual(suggestions["Cls2Impl"], "LibroApiImpl")
        self.assertEqual(suggestions["getFn3"], "getmetodo3")
        self.assertEqual(suggestions["mockCls2"], "mockLibroApi")
        self.assertEqual(result.text, "Cls2Impl getFn3 mockCls2")

    def test_fn1_y_fn10(self):
        result = restore_code("fn1 fn10 fn1", build_mapping())
        self.assertEqual(result.text, "metodo1 metodo10 metodo1")
        self.assertEqual(result.suspicious, [])


class TestStrings(unittest.TestCase):
    """08 E.6: STR_n completo, dentro de otro string y en comentarios."""

    def setUp(self):
        self.mapping = build_mapping()

    def test_completo(self):
        result = restore_code('val s = "STR_1"', self.mapping)
        self.assertEqual(result.text, 'val s = "hola mundo"')

    def test_raw_completo(self):
        result = restore_code('val s = "STR_2"', self.mapping)
        self.assertEqual(result.text, 'val s = """linea 1\nlinea 2"""')

    def test_dentro_de_otro(self):
        result = restore_code('val s = "x STR_1 y"', self.mapping)
        self.assertEqual(result.text, 'val s = "x hola mundo y"')
        self.assertEqual(result.warnings, [])

    def test_interpolado_dentro_de_otro(self):
        result = restore_code('val s = "a STR_3 b"', self.mapping)
        self.assertEqual(result.text, 'val s = "a total: $cantidad b"')
        self.assertEqual(len(result.warnings), 1)
        self.assertIn("interpolacion", result.warnings[0])

    def test_en_comentario(self):
        result = restore_code("//@ia revisa STR_1 y Cls1", self.mapping)
        self.assertEqual(result.text, '//@ia revisa "hola mundo" y LibroRepository')


class TestNombresConEspacios(unittest.TestCase):
    """08 E.7: nombres con espacios se restauran entre backticks."""

    def test_backticks(self):
        result = restore_code("val x = `prop1`", build_mapping())
        self.assertEqual(result.text, "val x = `nombre con espacio`")


class TestCodigoIncompleto(unittest.TestCase):
    """08 E.9: advertencias de codigo incompleto; `...` en string no cuenta."""

    def test_advertencias(self):
        code = (
            "fun fn1(...) {\n"
            "...\n"
            "    // resto igual\n"
            "}\n"
            "// existing code\n"
            "// sin cambios\n"
            'val x = println("...")\n'
        )
        result = restore_code(code, build_mapping())
        marcadas = [warning for warning in result.warnings if "linea" in warning]
        self.assertEqual(len(marcadas), 5)
        self.assertFalse(any("linea 7" in warning for warning in result.warnings))


class TestEspacioExacto(unittest.TestCase):
    """08 E.12: el espacio en blanco se conserva exacto."""

    def test_espacios(self):
        original = "fn1 (  x,\n\t y )  \n\n  z"
        result = restore_code(original, build_mapping())
        self.assertEqual(result.text, "metodo1 (  x,\n\t y )  \n\n  z")

    def test_sin_cambios_si_no_hay_alias(self):
        original = "  a  +  b\n\tc"
        result = restore_code(original, build_mapping())
        self.assertEqual(result.text, original)


class TestEntradasRaras(unittest.TestCase):
    """08 E.11: vacio, solo texto, marcadores rotos: nunca excepcion."""

    def test_raros(self):
        raros = ["", "   \n\t", "solo texto suelto", "`Cls1", "fn1(", "\x00 fin"]
        for text in raros:
            for restore in (restore_code, restore_prose):
                result = restore(text, build_mapping())
                self.assertIsInstance(result.text, str)


class TestRestoreProse(unittest.TestCase):
    """Restauracion de prosa: alias, TERM_n, STR_n y NEW_."""

    def test_prosa(self):
        result = restore_prose(
            "revisa Cls1 y TERM_1; usa STR_1", build_mapping()
        )
        self.assertEqual(
            result.text, 'revisa LibroRepository y tienda; usa "hola mundo"'
        )


class TestRestoreFilename(unittest.TestCase):
    """08 E.8 (parte de restauracion): nombres de archivo."""

    def setUp(self):
        self.mapping = build_mapping()

    def test_alias_conocido(self):
        self.assertEqual(restore_filename("Cls1.kt", self.mapping), "LibroRepository.kt")
        self.assertEqual(restore_filename("Cls2.kt", self.mapping), "LibroApi.kt")
        self.assertEqual(restore_filename("File1.kts", self.mapping), "build.gradle.kts")

    def test_marcador_de_duplicado(self):
        notes = []
        restored = restore_filename("Cls1.kt #2", self.mapping, notes)
        self.assertEqual(restored, "LibroRepository.kt")
        self.assertEqual(len(notes), 1)

    def test_sufijo_de_version(self):
        notes = []
        restored = restore_filename("Cls1__2.kt", self.mapping, notes)
        self.assertEqual(restored, "LibroRepository.kt")
        self.assertEqual(len(notes), 1)

    def test_archivo_nuevo(self):
        self.assertEqual(restore_filename("NEW_Algo.kt", self.mapping), "NEW_Algo.kt")

    def test_desconocido(self):
        notes = []
        self.assertIsNone(restore_filename("Raro.txt", self.mapping, notes))
        self.assertEqual(len(notes), 1)
        self.assertIn("desconocido", notes[0])


if __name__ == "__main__":
    unittest.main()
