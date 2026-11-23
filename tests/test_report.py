"""Tests de report.py (08 C.9 y 08 C.14, 04 F y 04 H).

Cubre: comentario con URL, termino que sobrevive, numero de 10 digitos,
regla de NEW_, nombres permitidos sin fuga, correos, IPv4, host con
.com/.mx/.net/.org, mensajes sin texto original, advertencias y el
chequeo de ida y vuelta con el restore_code real.
"""

from __future__ import annotations

import os
import unittest

from ofuscador.allowlist import Allowlist
from ofuscador.mapping import Mapping
from ofuscador.obfuscate import Block, InputDoc, obfuscate
from ofuscador.report import check_roundtrip, scan_leaks
from ofuscador.textproc import Options, Report


def _fixture_code(name: str) -> str:
    path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "fixtures", name
    )
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class TestFugasRed(unittest.TestCase):
    """08 C.9: fugas de red en un comentario conservado."""

    def test_url_en_comentario_da_error(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[
                    Block("Ejemplo.kt", "class Ejemplo {\n    //@ia ver https://x.com/a\n}")
                ],
            ),
            Options(),
        )
        self.assertTrue(
            any("URL" in error for error in result.report.errors)
        )

    def test_host_com_da_error(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Ejemplo.kt", "//@ia sitio example.net hoy\nclass Ejemplo {}")],
            ),
            Options(),
        )
        self.assertTrue(
            any("host" in error for error in result.report.errors)
        )

    def test_correo_da_error(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Ejemplo.kt", "//@ia contacto ventas@test.mx hoy\n")],
            ),
            Options(),
        )
        self.assertTrue(
            any("correo" in error for error in result.report.errors)
        )

    def test_ipv4_da_error(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Ejemplo.kt", "//@ia ip 10.0.0.1 aqui\n")],
            ),
            Options(),
        )
        self.assertTrue(
            any("IP" in error for error in result.report.errors)
        )


class TestPlainWordsCoherencia(unittest.TestCase):
    """plain_words_matching solo excusa palabras en minuscula."""

    def _scan(self, prompt, plain):
        original = InputDoc(
            prompt=prompt,
            blocks=[Block("Pagos.kt", "class Pagos { val monto = 1 }")],
        )
        obfuscated = InputDoc(
            prompt=prompt, blocks=[Block("Cls1.kt", "class Cls1 { val prop1 = 1 }")]
        )
        mapping = Mapping()
        mapping.ensure_symbol("Pagos", "Cls")
        mapping.ensure_symbol("monto", "prop")
        report = Report()
        report.plain_words_matching.extend(plain)
        scan_leaks(original, obfuscated, mapping, Allowlist.load_default(), report)
        return report

    def test_minuscula_en_plain_no_es_error(self):
        report = self._scan("el monto total", ["monto"])
        self.assertEqual(report.errors, [])
        self.assertTrue(
            any("plain_words_matching" in warning for warning in report.warnings)
        )

    def test_mayuscula_en_plain_si_es_error(self):
        report = self._scan("revisa Pagos", ["Pagos"])
        self.assertEqual(len(report.errors), 1)
        self.assertIn("nombre original", report.errors[0])
        self.assertNotIn("Pagos", report.errors[0])

    def test_prompt_con_pascal_simple_no_da_fuga(self):
        result = obfuscate(
            InputDoc(
                prompt="Revisa Payment y la clase Foo",
                blocks=[Block("Foo.kt", "class Foo { fun fooBar(p: Payment) {} }")],
            ),
            Options(),
        )
        self.assertEqual(result.report.errors, [])


class TestTerminoSobrevive(unittest.TestCase):
    """08 C.9: un termino que sobrevive produce error."""

    def test_termino_como_subcadena(self):
        # "sol" no se reemplaza dentro de "solar" (limite de palabra en la
        # prosa), pero el escaneo lo detecta como subcadena.
        result = obfuscate(
            InputDoc(prompt="revisa el solar", blocks=[], terms=["sol"]),
            Options(),
        )
        self.assertTrue(
            any("termino sensible" in error for error in result.report.errors)
        )

    def test_termino_sin_fuga_no_error(self):
        result = obfuscate(
            InputDoc(prompt="revisa la tienda", blocks=[], terms=["tienda"]),
            Options(),
        )
        self.assertEqual(result.report.errors, [])


class TestNumeroLargo(unittest.TestCase):
    """08 C.9: un numero de 10 digitos produce advertencia."""

    def test_numero_de_10_digitos(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Ejemplo.kt", "val ref = 1234567890\n")],
            ),
            Options(),
        )
        self.assertEqual(result.report.errors, [])
        self.assertTrue(
            any("digitos" in warning for warning in result.report.warnings)
        )


class TestNombreOriginal(unittest.TestCase):
    """Fuga de nombre original detectada y sin texto real en el mensaje."""

    def test_nombre_original_en_la_salida(self):
        original = InputDoc(prompt="", blocks=[Block("Pagos.kt", "class Pagos {}")])
        # Simula un fallo de ofuscacion: el nombre queda en la salida.
        obfuscated = InputDoc(prompt="", blocks=[Block("Cls1.kt", "class Pagos {}")])
        mapping = Mapping()
        alias = mapping.ensure_symbol("Pagos", "Cls")
        from ofuscador.textproc import Report

        report = Report()
        allowlist = type(
            "AllowlistVacia",
            (),
            {"keeps": lambda self, name: False, "terms": ()},
        )()
        scan_leaks(original, obfuscated, mapping, allowlist, report)
        self.assertTrue(
            any("nombre original" in error for error in report.errors)
        )
        self.assertTrue(any(alias in error for error in report.errors))
        self.assertFalse(
            any("Pagos" in error for error in report.errors)
        )

    def test_nombre_kept_no_es_fuga(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Ejemplo.kt", "class Helper {}")],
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


class TestNewIgnorado(unittest.TestCase):
    """Los identificadores NEW_ se ignoran en todos los escaneos."""

    def test_new_en_codigo_sin_fuga(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Ejemplo.kt", "val x = NEW_monto\n")],
                terms=["monto"],
            ),
            Options(),
        )
        self.assertEqual(result.report.errors, [])

    def test_new_en_prompt_sin_fuga(self):
        result = obfuscate(
            InputDoc(prompt="agrega NEW_monto al flujo", blocks=[]),
            Options(),
        )
        self.assertEqual(result.report.errors, [])


class TestAdvertencias(unittest.TestCase):
    """Advertencias por listas del reporte y strings interpolados."""

    def test_interpolacion(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Ejemplo.kt", 'val a = "x = $nombre"\n')],
            ),
            Options(),
        )
        self.assertTrue(
            any("interpolacion" in warning for warning in result.report.warnings)
        )

    def test_new_in_prompt(self):
        result = obfuscate(
            InputDoc(prompt="valida el validarCupo", blocks=[]),
            Options(),
        )
        self.assertTrue(
            any("new_in_prompt" in warning for warning in result.report.warnings)
        )

    def test_plain_words_sin_error_y_con_advertencia(self):
        result = obfuscate(
            InputDoc(
                prompt="el nombre se usa",
                blocks=[Block("Ejemplo.kt", "class Ejemplo { fun x(nombre: String) {} }")],
            ),
            Options(),
        )
        self.assertFalse(
            any("fuga" in error for error in result.report.errors)
        )
        self.assertTrue(
            any("plain_words_matching" in warning for warning in result.report.warnings)
        )


class TestIdaYVuelta(unittest.TestCase):
    """08 C.14: check_roundtrip con el restore_code real (04 H)."""

    def _docs(self):
        """Fixtures: ejemplo dorado y los dos fixtures de la carpeta."""
        dorado = InputDoc(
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
                    "interface LibroApi {\n"
                    '    @GET("libros/buscar")\n'
                    '    fun buscar(@Query("titulo") titulo: String): List<Libro>\n'
                    "}",
                ),
                Block("pruebas.kt", _fixture_code("pruebas.kt")),
                Block("mascotas.kt", _fixture_code("mascotas.kt")),
            ],
            terms=["mascota"],
        )
        return dorado

    def test_cada_fixture_devuelve_none(self):
        doc = self._docs()
        result = obfuscate(doc, Options())
        for original, ofuscado in zip(doc.blocks, result.doc.blocks):
            self.assertIsNone(
                check_roundtrip(original.code, ofuscado.code, result.mapping),
                "bloque %s" % ofuscado.filename,
            )

    def test_texto_vacio_devuelve_none(self):
        self.assertIsNone(check_roundtrip("", "", Mapping()))

    def test_new_se_restaura_igual(self):
        code = "val x = NEW_monto\n"
        self.assertIsNone(check_roundtrip(code, code, Mapping()))

    def test_corrupcion_da_mensaje_con_indice(self):
        doc = self._docs()
        result = obfuscate(doc, Options())
        corrupto = result.doc.blocks[0].code.replace("fn1", "fn2")
        message = check_roundtrip(
            doc.blocks[0].code, corrupto, result.mapping
        )
        self.assertIsNotNone(message)
        self.assertIn("posicion", message)
        self.assertRegex(message, r"posicion \d+")
        self.assertIn("tipo", message)
        # Nunca el texto: ni el nombre original ni el alias corrupto.
        self.assertNotIn("buscarLibros", message)
        self.assertNotIn("fn1", message)
        self.assertNotIn("fn2", message)

    def test_corrupcion_indica_tipo_de_token(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Ejemplo.kt", 'val a = "hola"\n')],
            ),
            Options(),
        )
        corrupto = result.doc.blocks[0].code.replace("STR_1", "STR_9")
        message = check_roundtrip(
            'val a = "hola"\n', corrupto, result.mapping
        )
        self.assertIsNotNone(message)
        self.assertIn("STRING", message)

    def test_corrupcion_que_cambia_cantidad(self):
        result = obfuscate(
            InputDoc(prompt="", blocks=[Block("Ejemplo.kt", "val x = 1\n")]),
            Options(),
        )
        corrupto = result.doc.blocks[0].code.replace("val x = 1", "val = 1")
        message = check_roundtrip("val x = 1\n", corrupto, result.mapping)
        self.assertIsNotNone(message)
        self.assertIn("IDENT", message)


class TestSegmentoDePaqueteConservado(unittest.TestCase):
    """Un parametro `view` junto a `import android.view.*` no es fuga: el
    segmento `view` del import lo deja la allowlist por prefijo."""

    def _ofuscar(self, codigo):
        return obfuscate(
            InputDoc(prompt="", blocks=[Block("Pantalla.kt", codigo)]), Options()
        )

    def test_parametro_view_con_import_de_clase(self):
        res = self._ofuscar(
            "import android.view.View\n\nclass Pantalla {\n"
            "    fun f(view: View) { view.alpha = 1f }\n}\n"
        )
        codigo = res.doc.blocks[0].code
        self.assertIn("import android.view.View", codigo)
        self.assertNotIn("(view:", codigo)
        self.assertEqual(res.report.errors, [])

    def test_parametro_view_con_import_estrella(self):
        res = self._ofuscar("import android.view.*\n\nfun f(view: View) { println(view) }\n")
        self.assertIn("import android.view.*", res.doc.blocks[0].code)
        self.assertEqual(res.report.errors, [])

    def test_alias_de_import_con_el_nombre_si_es_fuga(self):
        res = self._ofuscar(
            "import android.view.View as view\n\nfun f(view: View) { println(view) }\n"
        )
        self.assertTrue(any("fuga" in error for error in res.report.errors))

    def test_nombre_que_sobrevive_fuera_del_import_sigue_siendo_fuga(self):
        original = InputDoc(
            prompt="",
            blocks=[Block("Pantalla.kt", "import android.view.View\nfun f(view: View) {}\n")],
        )
        mapping = Mapping()
        mapping.ensure_symbol("view", "prop")
        filtrado = InputDoc(
            prompt="",
            blocks=[Block("Cls1.kt", "import android.view.View\nfun fn1(view: View) {}\n")],
        )
        report = Report()
        scan_leaks(original, filtrado, mapping, Allowlist.load_default(), report)
        self.assertTrue(any("fuga" in error for error in report.errors))

    def test_nombre_en_el_prompt_sigue_siendo_fuga(self):
        original = InputDoc(
            prompt="", blocks=[Block("Pantalla.kt", "import android.view.View\nfun f(view: View) {}\n")]
        )
        mapping = Mapping()
        mapping.ensure_symbol("view", "prop")
        filtrado = InputDoc(
            prompt="revisa view aqui",
            blocks=[Block("Cls1.kt", "import android.view.View\nfun fn1(prop1: View) {}\n")],
        )
        report = Report()
        scan_leaks(original, filtrado, mapping, Allowlist.load_default(), report)
        self.assertTrue(any("fuga" in error for error in report.errors))


if __name__ == "__main__":
    unittest.main()
