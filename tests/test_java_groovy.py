"""Java y Groovy (.gradle): lenguajes del perfil Android. Nombres ficticios."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from codeveil import lenguajes
from codeveil.checks import check_allowlist
from codeveil.lenguajes import perfiles
from codeveil.lenguajes.groovy import tokenize
from codeveil.obfuscate import Block, InputDoc, obfuscate
from codeveil.restore import restore_code
from codeveil.textproc import Options

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "android")


def _leer(nombre):
    with open(os.path.join(FIX, nombre), encoding="utf-8") as handle:
        return handle.read()


def _ofuscar(nombre):
    resultado = obfuscate(InputDoc(prompt="", blocks=[Block(nombre, _leer(nombre))]), Options())
    return resultado, resultado.doc.blocks[0].code


class Registro(unittest.TestCase):
    def test_extensiones(self):
        self.assertEqual(lenguajes.por_nombre_archivo("A.java").id, "java")
        self.assertEqual(lenguajes.por_nombre_archivo("build.gradle").id, "groovy")
        self.assertEqual(lenguajes.por_nombre_archivo("build.gradle.kts").id, "kotlin")
        self.assertEqual(lenguajes.por_nombre_archivo("A.kt").id, "kotlin")

    def test_perfil_android_acepta(self):
        self.assertEqual(
            perfiles.ANDROID.extensiones(),
            [".kt", ".kts", ".java", ".gradle", ".groovy", ".xml"],
        )
        self.assertFalse(perfiles.IOS.acepta("A.java"))

    def test_listas_validas(self):
        self.assertEqual(check_allowlist(), [])


class Lexer(unittest.TestCase):
    def test_sin_perdida_y_comillas_simples(self):
        fuente = "implementation 'a.b:c:1.0'\nx = '''m\nl'''\nf('it\'s')\n'sin cierre"
        tokens = tokenize(fuente)
        self.assertEqual("".join(t.text for t in tokens), fuente)
        cadenas = [t.text for t in tokens if t.type == "STRING"]
        self.assertEqual(cadenas[0], "'a.b:c:1.0'")
        self.assertEqual(cadenas[1], "'''m\nl'''")


class GradleGroovy(unittest.TestCase):
    def test_ofuscacion_y_vuelta(self):
        resultado, codigo = _ofuscar("build.gradle")
        for visible in ("implementation", "dependencies", "compileSdk", "defaultConfig", "def "):
            self.assertIn(visible, codigo)
        for oculto in ("petland", "tienda", "carrito", "tiendaUrl", "junit", "core-ktx"):
            self.assertNotIn(oculto, codigo)
        restaurado = restore_code(codigo, resultado.mapping, lenguajes.por_id("groovy"))
        self.assertEqual(restaurado.text,
                         _leer("build.gradle"))

    def test_kts_conserva_dsl(self):
        kts = 'plugins { id("com.android.application") }\ndependencies { implementation("a.b:c:1") }\n'
        resultado = obfuscate(InputDoc(prompt="", blocks=[Block("build.gradle.kts", kts)]), Options())
        codigo = resultado.doc.blocks[0].code
        self.assertIn("plugins", codigo)
        self.assertIn("implementation", codigo)


class JavaOfuscado(unittest.TestCase):
    def test_ofuscacion_y_vuelta(self):
        resultado, codigo = _ofuscar("CarritoJava.java")
        for visible in ("public class", "private static final int", "extends", "void", "@Override",
                        "findViewById", "Bundle", "TextView"):
            self.assertIn(visible, codigo)
        for oculto in ("CarritoJava", "MAX_PRODUCTOS", "mostrarAviso", "Productos", "Demasiados"):
            self.assertNotIn(oculto, codigo)
        restaurado = restore_code(codigo, resultado.mapping, lenguajes.por_id("java"))
        self.assertEqual(restaurado.text,
                         _leer("CarritoJava.java"))


if __name__ == "__main__":
    unittest.main()


import json
import shutil
import subprocess

NODE = shutil.which("node")
WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "codeveil", "web")


@unittest.skipUnless(NODE, "node no esta instalado")
class OrdenPorUso(unittest.TestCase):
    def test_mas_usadas_primero_y_empate_estable(self):
        script = (
            'const fs=require("fs"),vm=require("vm");const ctx={};vm.createContext(ctx);'
            'vm.runInContext(fs.readFileSync(process.argv[1],"utf8"),ctx);'
            'process.stdout.write(vm.runInContext(`JSON.stringify(['
            'ordenarPorUso([".kt",".kts",".java",".gradle",".xml"],{".gradle":3,".java":1,".xml":1}),'
            'ordenarPorUso([".kt",".xml"],{})])`,ctx));'
        )
        salida = subprocess.run(
            [NODE, "-e", script, os.path.join(WEB, "perfiles.js")],
            capture_output=True, text=True, timeout=30, check=True,
        )
        self.assertEqual(json.loads(salida.stdout), [
            [".gradle", ".java", ".xml", ".kt", ".kts"], [".kt", ".xml"],
        ])
