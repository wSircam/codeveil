"""Tests de la abstraccion por lenguaje y de Swift de punta a punta (etapa 9).

Dominios ficticios: una libreria y una tienda de mascotas.
"""

from __future__ import annotations

import os
import re
import tempfile
import unittest

from codeveil import lenguajes
from codeveil.allowlist import Allowlist
from codeveil.api import preview_turn_api
from codeveil.carpeta import Fragment
from codeveil.chats import ChatError, ChatStore
from codeveil.checks import check_allowlist
from codeveil.obfuscate import Block, InputDoc, obfuscate
from codeveil.report import check_roundtrip
from codeveil.respuesta import restaurar
from codeveil.server import crear_servidor
from codeveil.textproc import Options

FIXTURES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
# Nombres declarados en Swift (tipos, funciones, propiedades y casos).
DECLARED_RE = re.compile(
    r"\b(?:class|struct|enum|protocol|typealias|func|let|var|case)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
SWIFT_KEYWORDS = ("func", "let", "var", "struct", "protocol", "guard", "extension", "init")


def _fixture(name: str) -> str:
    with open(os.path.join(FIXTURES_DIR, name), encoding="utf-8") as handle:
        return handle.read()


def _swift_fixtures() -> list:
    return sorted(n for n in os.listdir(FIXTURES_DIR) if n.endswith(".swift"))


def _ofuscar(blocks, prompt=""):
    return obfuscate(InputDoc(prompt=prompt, blocks=blocks), Options())


class Registro(unittest.TestCase):
    def test_por_extension(self):
        self.assertEqual(lenguajes.por_nombre_archivo("A.kt").id, "kotlin")
        self.assertEqual(lenguajes.por_nombre_archivo("build.KTS").id, "kotlin")
        self.assertEqual(lenguajes.por_nombre_archivo("Libro.swift").id, "swift")
        self.assertEqual(lenguajes.por_nombre_archivo("SinExtension").id, "kotlin")
        self.assertIsNone(lenguajes.por_nombre_archivo("script.py"))
        self.assertIsNone(lenguajes.por_nombre_archivo("Vista.m"))

    def test_para_config(self):
        config = lenguajes.para_config()
        self.assertEqual(config[0], {"id": "kotlin", "extensiones": [".kt", ".kts"]})
        self.assertIn({"id": "swift", "extensiones": [".swift"]}, config)

    def test_api_config_entrega_lenguajes(self):
        with tempfile.TemporaryDirectory() as home:
            servidor = crear_servidor(home, {"workspace_root": os.path.join(home, "w")}, puerto=0)
            try:
                datos = servidor.app.config_json()
            finally:
                servidor.server_close()
        self.assertEqual(datos["lenguajes"], lenguajes.para_config())

    def test_listas_validas(self):
        self.assertEqual(check_allowlist(), [])

    def test_kotlin_log_y_big(self):
        base = Allowlist.load_default()
        self.assertEqual(base.category_of("Log"), "android")
        self.assertEqual(base.category_of("BigDecimal"), "kotlin")
        self.assertEqual(base.category_of("BigInteger"), "kotlin")

    def test_allowlist_por_lenguaje(self):
        base = Allowlist.load_default()
        self.assertFalse(base.keeps("guard"))
        swift = base.con_lenguajes(("swift",))
        self.assertTrue(swift.keeps("guard"))
        self.assertTrue(swift.keeps("URLSession"))
        self.assertEqual(swift.category_of("UIViewController"), "apple")
        self.assertFalse(swift.keeps("ViewModel"))
        self.assertFalse(swift.keeps("Intent"))


class SwiftOfuscado(unittest.TestCase):
    def test_ejemplo_del_problema(self):
        code = '@objc func validarIsbn(_ isbn: String) -> Bool { let url = "https://x.com/a" }'
        result = _ofuscar([Block("Validador.swift", code)])
        self.assertEqual(
            result.doc.blocks[0].code,
            '@objc func fn1(_ prop1: String) -> Bool { let url = "STR_1" }',
        )
        self.assertEqual(result.report.errors, [])

    def test_fixtures_roundtrip_y_keywords(self):
        for name in _swift_fixtures():
            with self.subTest(fixture=name):
                code = _fixture(name)
                result = _ofuscar([Block(name, code)])
                salida = result.doc.blocks[0].code
                failure = check_roundtrip(
                    code, salida, result.mapping, lenguajes.por_id("swift")
                )
                self.assertIsNone(failure)
                self.assertEqual(result.report.errors, [])
                for keyword in SWIFT_KEYWORDS:
                    if re.search(r"\b%s\b" % keyword, code):
                        self.assertRegex(salida, r"\b%s\b" % keyword)

    def test_ningun_nombre_declarado_no_permitido_en_la_salida(self):
        allow = Allowlist.load_default(lenguajes_activos=("swift",))
        for name in _swift_fixtures():
            code = _fixture(name)
            result = _ofuscar([Block(name, code)])
            salida = result.doc.blocks[0].code
            declarados = set(DECLARED_RE.findall(code))
            self.assertGreater(len(declarados), 5)
            for declarado in sorted(declarados):
                if allow.keeps(declarado):
                    continue
                with self.subTest(fixture=name, alias=result.mapping.alias_of(declarado)):
                    self.assertNotRegex(salida, r"\b%s\b" % re.escape(declarado))

    def test_import_de_modulos(self):
        code = "import Foundation\nimport UIKit\nimport LibreriaKit\nimport struct Estantes.Repisa\n"
        salida = _ofuscar([Block("A.swift", code)]).doc.blocks[0].code
        self.assertEqual(
            salida,
            "import Foundation\nimport UIKit\nimport pkg1\nimport struct pkg2.Cls1\n",
        )

    def test_interpolacion_reemplazada_completa(self):
        result = _ofuscar([Block("A.swift", 'let saludo = "Hola \\(nombreLector)"')])
        self.assertEqual(result.doc.blocks[0].code, 'let prop1 = "STR_1"')
        self.assertEqual(result.report.strings_interpolated, 1)
        self.assertIn(
            "advertencia: strings con interpolacion reemplazados completos",
            result.report.warnings,
        )

    def test_string_sin_letras_se_conserva(self):
        code = 'let separador = ", "\nlet raw = #"-"#'
        salida = _ofuscar([Block("A.swift", code)]).doc.blocks[0].code
        self.assertEqual(salida, 'let prop1 = ", "\nlet prop2 = #"-"#')

    def test_comentarios(self):
        code = "/* a /* b */ */\nstruct Libro {}\nlet x = 1 // nota\n//@ia revisar Libro"
        salida = _ofuscar([Block("A.swift", code)]).doc.blocks[0].code
        self.assertEqual(salida, "struct Cls1 {}\nlet x = 1\n//@ia revisar Cls1")

    def test_kotlin_no_se_deja_en_swift(self):
        salida = _ofuscar([Block("A.swift", "let intent = Intent()")]).doc.blocks[0].code
        self.assertNotIn("Intent", salida)


class Mezcla(unittest.TestCase):
    KOTLIN = "class LibroRepository(val api: LibroApi) {\n    fun buscarLibro(): Libro = api.libro()\n}"
    SWIFT = "struct Libro {\n    let titulo: String\n}\nfunc buscarLibro() -> Libro? { nil }"

    def test_mapa_compartido(self):
        result = _ofuscar(
            [Block("LibroRepository.kt", self.KOTLIN), Block("Libro.swift", self.SWIFT)],
            prompt="Revisa Libro",
        )
        kotlin, swift = result.doc.blocks
        alias = result.mapping.alias_of("Libro")
        self.assertIn(alias, kotlin.code)
        self.assertIn("struct %s" % alias, swift.code)
        self.assertEqual(swift.filename, alias + ".swift")
        fn = result.mapping.alias_of("buscarLibro")
        self.assertIn("fun %s()" % fn, kotlin.code)
        self.assertIn("func %s()" % fn, swift.code)
        self.assertEqual(result.doc.prompt, "Revisa %s" % alias)
        self.assertIsNone(check_roundtrip(self.KOTLIN, kotlin.code, result.mapping))
        self.assertIsNone(
            check_roundtrip(self.SWIFT, swift.code, result.mapping, lenguajes.por_id("swift"))
        )
        self.assertEqual(result.report.errors, [])

    def test_respuesta_por_lenguaje(self):
        result = _ofuscar([Block("Libro.swift", 'let r = #"a"#\nstruct Libro {}')])
        swift = result.doc.blocks[0].code
        texto = "Cambio:\n```swift\n%s\n```\nArchivo: %s\n```\n%s\n```" % (
            swift, result.doc.blocks[0].filename, swift,
        )
        restaurado = restaurar(texto, result.mapping)
        codigos = [s["code"] for s in restaurado["segmentos"] if s["tipo"] == "codigo"]
        self.assertEqual(codigos, ['let r = #"a"#\nstruct Libro {}'] * 2)


class ExtensionDesconocida(unittest.TestCase):
    def test_obfuscate_rechaza_el_bloque(self):
        result = _ofuscar([Block("script.py", "secreto = 1"), Block("A.kt", "class A")])
        self.assertEqual(len(result.doc.blocks), 1)
        self.assertEqual(
            result.report.errors,
            ["extension no soportada: .py (soportadas: .kt, .kts, .java, .gradle, .groovy, .swift, .xml)"],
        )
        self.assertNotIn("secreto", result.doc.blocks[0].code)

    def test_envio_api_rechazado(self):
        with tempfile.TemporaryDirectory() as home:
            chat = ChatStore(home).create("prueba", "objetivo", "api", [])
            with self.assertRaises(ChatError) as error:
                preview_turn_api(chat, "hola", [Fragment("vista.m", "@interface X @end")])
            self.assertIn("extension no soportada: .m", str(error.exception))

    def test_envio_api_swift(self):
        with tempfile.TemporaryDirectory() as home:
            chat = ChatStore(home).create("prueba", "objetivo", "api", [], "ios")
            previa = preview_turn_api(
                chat, "revisa", [Fragment("Libro.swift", "struct Libro { let titulo: String }")]
            )
            self.assertTrue(previa.ok, previa.error)
            self.assertIn("```swift\nstruct Cls1 { let prop1: String }\n```", previa.texto)


if __name__ == "__main__":
    unittest.main()
