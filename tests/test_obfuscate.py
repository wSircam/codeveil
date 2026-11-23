"""Tests de obfuscate (08 C): ejemplo dorado, strings, comentarios,
package/import, terminos, nombres de archivo, NEW_ y continuar un chat."""

from __future__ import annotations

import os
import re
import unittest

from ofuscador.obfuscate import Block, InputDoc, obfuscate
from ofuscador.report import check_roundtrip
from ofuscador.textproc import Options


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


class TestDorado(unittest.TestCase):
    """08 C.1: ejemplo dorado completo de 03 (4.2)."""

    def setUp(self):
        self.result = obfuscate(build_doc(), Options())

    def test_prompt(self):
        self.assertEqual(
            self.result.doc.prompt,
            "`fn1` en Cls1 llama a `Cls2.fn2`. Quiero agregar un parametro "
            "idioma que viaje hasta la API.",
        )

    def test_bloque_1(self):
        block = self.result.doc.blocks[0]
        self.assertEqual(block.filename, "Cls1.kt")
        self.assertEqual(
            block.code,
            "package com.pkg1.pkg2\n\n"
            "import javax.inject.Inject\n\n"
            "class Cls1 @Inject constructor(private val prop1: Cls2) {\n"
            "    fun fn1(prop2: String): List<Cls3> {\n"
            '        println("STR_1")\n'
            "        return prop1.fn2(prop2)\n"
            "    }\n"
            "}",
        )

    def test_bloque_2(self):
        block = self.result.doc.blocks[1]
        self.assertEqual(block.filename, "Cls2.kt")
        self.assertEqual(
            block.code,
            "package com.pkg1.pkg2\n\n"
            "import retrofit2.http.GET\n"
            "import retrofit2.http.Query\n\n"
            "interface Cls2 {\n"
            '    @GET("STR_2")\n'
            '    fun fn2(@Query("STR_3") prop2: String): List<Cls3>\n'
            "}",
        )

    def test_mapa(self):
        mapping = self.result.mapping
        self.assertEqual(mapping.files["LibroRepository.kt"], "Cls1.kt")
        self.assertEqual(mapping.files["LibroApi.kt"], "Cls2.kt")
        self.assertEqual(mapping.alias_of("LibroRepository"), "Cls1")
        self.assertEqual(mapping.alias_of("LibroApi"), "Cls2")
        self.assertEqual(mapping.alias_of("Libro"), "Cls3")
        self.assertEqual(mapping.alias_of("api"), "prop1")
        self.assertEqual(mapping.alias_of("buscarLibros"), "fn1")
        self.assertEqual(mapping.alias_of("buscar"), "fn2")
        self.assertEqual(mapping.alias_of("titulo"), "prop2")
        self.assertEqual(mapping.alias_of("tienda"), "pkg1")
        self.assertEqual(mapping.alias_of("libros"), "pkg2")

    def test_conteos(self):
        self.assertEqual(
            self.result.report.counts,
            {"Cls": 3, "STR": 3, "fn": 2, "pkg": 2, "prop": 2},
        )
        self.assertEqual(self.result.report.strings_total, 3)
        self.assertEqual(self.result.report.strings_interpolated, 1)

    def test_sin_errores(self):
        self.assertEqual(self.result.report.errors, [])


class TestStrings(unittest.TestCase):
    """08 C.2: regla de strings."""

    def setUp(self):
        self.result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[
                    Block(
                        "Ejemplo.kt",
                        'val a = "hola"\n'
                        'val b = "hola"\n'
                        'val vacio = ""\n'
                        'val separador = ", "\n'
                        'val raw = """linea1\nlinea2"""\n'
                        'val interp = "x = $nombre"\n',
                    )
                ],
            ),
            Options(),
        )
        self.code = self.result.doc.blocks[0].code

    def test_mismo_literal_mismo_alias(self):
        self.assertIn('val a = "STR_1"', self.code)
        self.assertIn('val b = "STR_1"', self.code)

    def test_vacio_y_separador_se_conservan(self):
        self.assertIn('= ""', self.code)
        self.assertIn('= ", "', self.code)

    def test_raw_varias_lineas(self):
        self.assertIn('"STR_', self.code)

    def test_interpolacion_contada(self):
        self.assertEqual(self.result.report.strings_interpolated, 1)


class TestComentarios(unittest.TestCase):
    """08 C.3: comentarios."""

    def setUp(self):
        self.result = obfuscate(
            InputDoc(
                prompt="revisa el codigo",
                blocks=[
                    Block(
                        "Ejemplo.kt",
                        "class Ejemplo {\n"
                        "    // solo comentario\n"
                        "    val x = 1 // al final de linea\n"
                        "    fun buscarMascotas(nombre: String) {}\n"
                        "    //@ia revisa buscarMascotas\n"
                        "}\n",
                    )
                ],
            ),
            Options(),
        )
        self.code = self.result.doc.blocks[0].code

    def test_linea_solo_comentario_desaparece(self):
        self.assertNotIn("solo comentario", self.code)
        self.assertNotIn("\n\n\n", self.code)

    def test_comentario_al_final_de_linea(self):
        line = next(
            line for line in self.code.split("\n") if "val" in line
        )
        self.assertFalse(line.endswith(" "))

    def test_comentario_marcado_se_conserva(self):
        self.assertIn("//@ia revisa fn1", self.code)

    def test_kdoc_se_elimina(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[
                    Block(
                        "Ejemplo.kt",
                        "/** Documentacion\n * de la clase */\nclass Ejemplo {}",
                    )
                ],
            ),
            Options(),
        )
        self.assertNotIn("Documentacion", result.doc.blocks[0].code)


class TestBackticks(unittest.TestCase):
    """08 C.4: test con nombre entre backticks."""

    def test_nombre_entre_backticks(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[
                    Block(
                        "Ejemplo.kt",
                        'class Ejemplo {\n'
                        '    @Test\n'
                        '    fun `devuelve vacio cuando no hay mascotas`() {}\n'
                        '}\n',
                    )
                ],
            ),
            Options(),
        )
        code = result.doc.blocks[0].code
        self.assertNotIn("devuelve", code)
        self.assertNotIn("`", code)
        self.assertRegex(code, r"fun fn\d+\(\)")


class TestTerminos(unittest.TestCase):
    """08 C.5: terminos sensibles."""

    def test_ident_con_termino_se_ofusca(self):
        result = obfuscate(
            InputDoc(
                prompt="revisa TiendaApi",
                blocks=[Block("Ejemplo.kt", "class TiendaApi {}")],
                terms=["tienda"],
            ),
            Options(),
        )
        self.assertNotIn("TiendaApi", result.doc.blocks[0].code)

    def test_termino_en_prompt_con_mayusculas(self):
        result = obfuscate(
            InputDoc(
                prompt="revisa Tienda y TIENDA",
                blocks=[],
                terms=["tienda"],
            ),
            Options(),
        )
        self.assertEqual(result.doc.prompt, "revisa TERM_1 y TERM_1")

    def test_termino_corto_da_error(self):
        result = obfuscate(
            InputDoc(prompt="revisa", blocks=[], terms=["ab"]),
            Options(),
        )
        self.assertTrue(
            any("invalido" in error for error in result.report.errors)
        )


class TestNombresDeArchivo(unittest.TestCase):
    """08 C.7: nombres de archivo."""

    def test_stem_coincide_con_alias_de_clase(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("MascotaRepository.kt", "class MascotaRepository {}")],
            ),
            Options(),
        )
        self.assertEqual(result.doc.blocks[0].filename, "Cls1.kt")
        self.assertEqual(
            result.mapping.alias_of("MascotaRepository"), "Cls1"
        )

    def test_dos_bloques_mismo_archivo(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[
                    Block("Mascota.kt", "class Mascota {}"),
                    Block("Mascota.kt", "class Mascota {}"),
                ],
            ),
            Options(),
        )
        names = [block.filename for block in result.doc.blocks]
        self.assertEqual(names[0], "Cls1.kt")
        self.assertEqual(names[1], "Cls1.kt #2")

    def test_stem_sin_identificador(self):
        result = obfuscate(
            InputDoc(prompt="", blocks=[Block("build.gradle.kts", "plugins {}")]),
            Options(),
        )
        self.assertEqual(result.doc.blocks[0].filename, "File1.kts")


class TestPackageImport(unittest.TestCase):
    """08 C.8: package e import."""

    def test_package(self):
        result = obfuscate(
            InputDoc(prompt="", blocks=[Block("A.kt", "package com.tienda.mascotas\nclass A {}")]),
            Options(),
        )
        self.assertIn("package com.pkg1.pkg2", result.doc.blocks[0].code)

    def test_import_allowlist_queda_igual(self):
        result = obfuscate(
            InputDoc(prompt="", blocks=[Block("A.kt", "import javax.inject.Inject\nclass A {}")]),
            Options(),
        )
        self.assertIn("import javax.inject.Inject", result.doc.blocks[0].code)

    def test_import_ultimo_segmento_comparte_alias_con_la_clase(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[
                    Block(
                        "Ejemplo.kt",
                        "import com.tienda.mascotas.Mascota\n"
                        "class Ejemplo {\n"
                        "    val mascota: Mascota? = null\n"
                        "}\n",
                    )
                ],
            ),
            Options(),
        )
        code = result.doc.blocks[0].code
        alias = result.mapping.alias_of("Mascota")
        self.assertIn("import com.pkg1.pkg2.%s" % alias, code)
        self.assertIn(": %s?" % alias, code)

    def test_import_con_alias(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Ejemplo.kt", "import x.Y as Zeta\nclass Ejemplo {}")],
            ),
            Options(keep_short_names=False),
        )
        code = result.doc.blocks[0].code
        self.assertIn(" as ", code)
        self.assertNotIn("Zeta", code)


class TestNew(unittest.TestCase):
    """08 C.13: regla de NEW_."""

    def test_new_en_codigo_queda_igual(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Ejemplo.kt", "class Ejemplo {\n    fun NEW_validarMonto() {}\n}")],
            ),
            Options(),
        )
        self.assertIn("NEW_validarMonto", result.doc.blocks[0].code)
        self.assertIsNone(result.mapping.alias_of("NEW_validarMonto"))

    def test_new_en_prompt_sin_error(self):
        result = obfuscate(
            InputDoc(prompt="agrega NEW_validarMonto al flujo", blocks=[]),
            Options(),
        )
        self.assertIn("NEW_validarMonto", result.doc.prompt)
        self.assertEqual(result.report.errors, [])


class TestContinuarChat(unittest.TestCase):
    """08 C.11: continuar con un Mapping existente."""

    def test_segundo_documento_conserva_alias(self):
        first = obfuscate(build_doc(), Options())
        second = obfuscate(
            InputDoc(
                prompt="`LibroRepository` tambien necesita `guardar`",
                blocks=[Block("LibroRepository.kt", "class LibroRepository {}")],
            ),
            Options(),
            mapping=first.mapping,
        )
        self.assertEqual(
            second.mapping.alias_of("LibroRepository"), "Cls1"
        )
        # 'guardar' es nuevo en prosa: kind por forma (prop), y el
        # contador continua despues de fn1/fn2 y prop1/prop2 del primero.
        self.assertEqual(
            second.mapping.alias_of("guardar"), "prop3"
        )
        self.assertEqual(
            first.doc.blocks[0].filename, "Cls1.kt"
        )


class TestKeepShortNames(unittest.TestCase):
    """08 C.12: keep_short_names=False."""

    def test_nombre_corto_se_ofusca(self):
        result = obfuscate(
            InputDoc(prompt="", blocks=[Block("T.kt", "class T {}")]),
            Options(keep_short_names=False),
        )
        self.assertIn("class Cls1 {}", result.doc.blocks[0].code)

    def test_it_sigue_sin_ofuscar(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Ejemplo.kt", "val lista = items.filter { it.activo }")],
            ),
            Options(keep_short_names=False),
        )
        self.assertIn("it", result.doc.blocks[0].code)


FIXTURES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
# Clases, interfaces y objetos declarados con nombre PascalCase.
DECLARED_CLASS_RE = re.compile(
    r"\b(?:class|interface|object)\s+([A-Z][A-Za-z0-9_]*)"
)


def _fixture_names() -> list:
    """Fixtures .kt de tests/fixtures, en orden estable."""
    return sorted(name for name in os.listdir(FIXTURES_DIR) if name.endswith(".kt"))


def _read_fixture(name: str) -> str:
    with open(os.path.join(FIXTURES_DIR, name), encoding="utf-8") as handle:
        return handle.read()


class TestFugasEnPrompt(unittest.TestCase):
    """Bug 1: nombres del codigo con mayuscula no quedan reales en el prompt."""

    def test_pascal_simple_del_codigo_se_reemplaza(self):
        result = obfuscate(
            InputDoc(
                prompt="Revisa Payment y la clase Foo",
                blocks=[Block("Foo.kt", "class Foo { fun fooBar(p: Payment) {} }")],
                terms=[],
            ),
            Options(),
        )
        prompt = result.doc.prompt
        self.assertNotIn("Payment", prompt)
        self.assertNotIn("Foo", prompt)
        self.assertEqual(
            prompt,
            "Revisa %s y la clase %s"
            % (result.mapping.alias_of("Payment"), result.mapping.alias_of("Foo")),
        )
        self.assertFalse(any("fuga" in error for error in result.report.errors))
        self.assertEqual(result.report.plain_words_matching, [])

    def test_minuscula_del_codigo_sigue_como_advertencia(self):
        result = obfuscate(
            InputDoc(
                prompt="el amount de Foo",
                blocks=[Block("Foo.kt", "class Foo { val amount = 1 }")],
            ),
            Options(),
        )
        self.assertEqual(
            result.doc.prompt, "el amount de %s" % result.mapping.alias_of("Foo")
        )
        self.assertEqual(result.report.plain_words_matching, ["amount"])
        self.assertFalse(any("fuga" in error for error in result.report.errors))

    def test_allowlist_se_deja_en_el_prompt(self):
        result = obfuscate(
            InputDoc(
                prompt="Foo recibe un String",
                blocks=[Block("Foo.kt", "class Foo(val s: String)")],
            ),
            Options(),
        )
        self.assertEqual(
            result.doc.prompt, "%s recibe un String" % result.mapping.alias_of("Foo")
        )

    def test_comentario_marcado_con_pascal_simple(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Foo.kt", "class Foo {\n    //@ia revisar Foo aqui\n}")],
            ),
            Options(),
        )
        self.assertIn("//@ia revisar Cls1 aqui", result.doc.blocks[0].code)


class TestTerminosConPrioridad(unittest.TestCase):
    """Bug 2: un termino CamelCase en el prompt va a TERM_n, no a Cls_n."""

    def test_termino_camelcase_en_prompt(self):
        result = obfuscate(
            InputDoc(
                prompt="Problema en AcmeBank con SPEI",
                blocks=[Block("Foo.kt", "class Foo {}")],
                terms=["AcmeBank", "SPEI"],
            ),
            Options(),
        )
        self.assertEqual(result.doc.prompt, "Problema en TERM_1 con TERM_2")
        self.assertEqual(result.report.new_in_prompt, [])
        self.assertIsNone(result.mapping.alias_of("AcmeBank"))
        self.assertEqual(result.report.errors, [])

    def test_identificador_que_contiene_termino_se_ofusca(self):
        code = "class AcmeBankClient {\n    fun pagar() {}\n}\n"
        result = obfuscate(
            InputDoc(
                prompt="AcmeBankClient falla con AcmeBank",
                blocks=[Block("AcmeBankClient.kt", code)],
                terms=["AcmeBank"],
            ),
            Options(),
        )
        alias = result.mapping.alias_of("AcmeBankClient")
        self.assertIsNotNone(alias)
        self.assertEqual(result.doc.prompt, "%s falla con TERM_1" % alias)
        self.assertNotIn("AcmeBank", result.doc.blocks[0].code)
        self.assertNotIn("AcmeBank", result.doc.blocks[0].filename)
        self.assertEqual(result.report.errors, [])
        self.assertIsNone(
            check_roundtrip(code, result.doc.blocks[0].code, result.mapping)
        )


class TestPropiedadClasesDeFixtures(unittest.TestCase):
    """Propiedad: ninguna clase declarada del fixture queda en el prompt."""

    def _check(self, name, terms):
        code = _read_fixture(name)
        declared = sorted(set(DECLARED_CLASS_RE.findall(code)))
        self.assertTrue(declared)
        prompt = "Revisa " + ", ".join(declared) + ". " + " y ".join(
            "(%s)" % item for item in declared
        )
        result = obfuscate(
            InputDoc(prompt=prompt, blocks=[Block(name, code)], terms=terms),
            Options(),
        )
        for declared_name in declared:
            pattern = r"\b%s\b" % re.escape(declared_name)
            self.assertIsNone(
                re.search(pattern, result.doc.prompt), "fixture %s" % name
            )
        self.assertFalse(
            any("nombre original" in error for error in result.report.errors)
        )
        self.assertIsNone(
            check_roundtrip(code, result.doc.blocks[0].code, result.mapping)
        )

    def test_fixtures_sin_terminos(self):
        for name in _fixture_names():
            with self.subTest(fixture=name):
                self._check(name, [])

    def test_fixtures_con_terminos(self):
        for name in _fixture_names():
            with self.subTest(fixture=name):
                self._check(name, ["mascota"])
