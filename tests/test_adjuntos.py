"""Etapa 10: adjuntar archivos o carpeta y segmentos de lineas (06).

Lo verificable del lado servidor (estaticos, CSP, envio con muchos
fragmentos) y, si hay `node`, las funciones puras de rangos.js.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import unittest

from ofuscador.server import ESTATICOS, WEB_DIR

from test_server import ServidorBase

NUEVOS = ("rangos.js", "adjuntos.js")
JS_PAGINA = tuple(sorted(n for n in ESTATICOS if n.endswith(".js")))


def leer_web(nombre: str) -> str:
    with open(os.path.join(str(WEB_DIR), nombre), "r", encoding="utf-8") as handle:
        return handle.read()


class TestEstaticosAdjuntos(ServidorBase):
    """Los modulos nuevos se sirven y la politica de seguridad no cambia."""

    def test_estaticos_nuevos_y_csp(self):
        for nombre in NUEVOS:
            codigo, cabeceras, cuerpo = self.get("/static/" + nombre)
            self.assertEqual(codigo, 200, nombre)
            valores = {n.lower(): v for n, v in cabeceras}
            self.assertTrue(valores["content-type"].startswith("text/javascript"))
            self.assertEqual(valores["cache-control"], "no-store")
            self.assertGreater(len(cuerpo), 100)
        codigo, cabeceras, _ = self.get("/")
        valores = {n.lower(): v for n, v in cabeceras}
        self.assertEqual(valores["content-security-policy"], "default-src 'self'")
        codigo, _, _ = self.get("/static/otro.js")
        self.assertEqual(codigo, 404)

    def test_pagina_enlaza_modulos_y_entradas(self):
        html = leer_web("index.html")
        for nombre in JS_PAGINA:
            self.assertIn('src="/static/%s"' % nombre, html)
        # Sin JS inline (la CSP lo bloquearia).
        for etiqueta in re.findall(r"<script\b[^>]*>", html):
            self.assertIn("src=", etiqueta)
        self.assertRegex(html, r'<input id="adj-input-archivos"[^>]*\bmultiple\b')
        self.assertRegex(html, r'<input id="adj-input-carpeta"[^>]*\bwebkitdirectory\b')
        self.assertIn('<dialog id="dialog-adjuntos"', html)
        self.assertIn('<dialog id="dialog-recrear"', html)
        self.assertIn('id="recrear-riesgo"', html)
        # Orden: los modulos nuevos van antes de app.js, que los cablea.
        self.assertLess(html.index("rangos.js"), html.index("app.js"))
        self.assertLess(html.index("adjuntos.js"), html.index("app.js"))

    def test_js_sin_innerhtml_ni_urls_ni_rutas_al_servidor(self):
        for nombre in JS_PAGINA:
            texto = leer_web(nombre)
            self.assertNotIn("innerHTML", texto, nombre)
            self.assertNotIn("window.confirm", texto, nombre)
            self.assertNotIn("http://", texto, nombre)
            self.assertNotIn("https://", texto, nombre)
        # El adjuntar lee en el navegador y no habla con el servidor.
        for nombre in NUEVOS:
            texto = leer_web(nombre)
            self.assertNotIn("fetch(", texto)
            self.assertNotIn("api(", texto)
        # Lo que viaja es code; ni la ruta ni el texto completo salen del navegador.
        self.assertNotIn("webkitRelativePath", leer_web("preview.js"))
        self.assertNotIn("completo", leer_web("preview.js"))
        self.assertNotIn("ubicacion", leer_web("preview.js"))


class TestEnvioMuchosFragmentos(ServidorBase):
    """Un envio con 30 fragmentos funciona dentro del limite de 5 MB."""

    def fragmentos(self, n, metodos, unicos):
        resultado = []
        for i in range(n):
            lineas = ["class Clase%d {" % i]
            for j in range(metodos):
                lineas.append(
                    "    fun metodo%d(x: Int): Int = x + %d" % (j % unicos, j)
                )
            lineas.append("}")
            resultado.append({
                "filename": "Archivo%d.kt" % i,
                "label": "",
                "code": "\n".join(lineas),
                "mode": "auto",
            })
        return resultado

    def test_tope_de_1_mb_cabe_en_el_cuerpo_maximo(self):
        """El tope total de la pagina (1 MB) deja holgura bajo los 5 MB."""
        fragmentos = self.fragmentos(30, 30000 // 40, 10)
        # Peor caso razonable: UTF-8 de JSON.stringify con todo en una linea.
        tope = 1024 * 1024
        relleno = "x" * (tope // 30)
        cuerpo = {"message": "m", "proveedor": None, "modelo": None,
                  "fragments": [dict(f, code=relleno) for f in fragmentos]}
        tam = len(json.dumps(cuerpo, ensure_ascii=False).encode("utf-8"))
        self.assertLess(tam, 2 * tope)
        self.assertLess(tam, 5 * 1024 * 1024)

    def test_30_fragmentos_previsualizar(self):
        chat = self.crear_chat(mode="api")
        fragmentos = self.fragmentos(30, 20, 10)
        cuerpo = {"message": "revisa", "fragments": fragmentos,
                  "proveedor": None, "modelo": None}
        codigo, _, datos = self.post(
            "/api/chats/%s/previsualizar" % chat["id"], cuerpo
        )
        self.assertEqual(codigo, 200)
        previa = json.loads(datos)
        self.assertTrue(previa["ok"], previa)
        # Alias coherentes entre archivos: ningun nombre real sobrevive.
        for i in (0, 15, 29):
            self.assertNotIn("Clase%d" % i, previa["markdown"])
        self.assertNotIn("metodo3", previa["markdown"])

    def test_cuerpo_sobre_el_tope_sigue_dando_413(self):
        chat = self.crear_chat(mode="api")
        codigo, _, _ = self.post(
            "/api/chats/%s/previsualizar" % chat["id"],
            bruto=b"x" * (5 * 1024 * 1024 + 1),
        )
        self.assertEqual(codigo, 413)

    def test_segmento_viaja_sin_el_resto_del_archivo(self):
        """El servidor solo ve lo que llega en code (el rango ya aplicado)."""
        chat = self.crear_chat(mode="api")
        fragmentos = [{
            "filename": "Parcial.kt", "label": "",
            "code": "fun segmento(): Int = 1\n", "mode": "auto",
        }]
        codigo, _, datos = self.post(
            "/api/chats/%s/previsualizar" % chat["id"],
            {"message": "m", "fragments": fragmentos,
             "proveedor": None, "modelo": None},
        )
        self.assertEqual(codigo, 200)
        self.assertNotIn("completo", json.loads(datos)["markdown"])


NODE = shutil.which("node")

SCRIPT_NODE = r"""
const fs = require("fs");
const vm = require("vm");
const ctx = { extensionesSoportadas: () => [".kt", ".kts"] };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
const r = vm.runInContext(`JSON.stringify({
  lineas: [contarLineas(""), contarLineas("a"), contarLineas("a\\n"), contarLineas("a\\nb"), contarLineas("a\\n\\n")],
  base: [nombreBase("a/b/C.kt"), nombreBase("a\\\\b\\\\C.kt"), nombreBase("C.kt")],
  ext: [esExtensionSoportada("X.KT"), esExtensionSoportada("X.kts"), esExtensionSoportada("X.txt"), esExtensionSoportada("Makefile"), esExtensionSoportada(".kt")],
  ign: [enCarpetaIgnorada("p/build/X.kt"), enCarpetaIgnorada("p/a/.git/X.kt"), enCarpetaIgnorada("p/a/X.kt"), enCarpetaIgnorada("build/X.kt"), enCarpetaIgnorada("p/Pods/X.kt"), enCarpetaIgnorada("p/DerivedData/a/X.kt"), enCarpetaIgnorada("")],
  seg: [segmentoDeLineas("a\\nb\\nc\\nd\\n", 2, 3), segmentoDeLineas("a\\nb", 2, 2), segmentoDeLineas("a\\nb", null, null)],
  rango: [parsearRango("", "", 10), parsearRango("1", "10", 10), parsearRango("3", "", 10), parsearRango("", "4", 10), parsearRango("5", "4", 10), parsearRango("0", "4", 10), parsearRango("1", "11", 10), parsearRango("a", "", 10)],
  tam: [formatearTamano(10), formatearTamano(2048), formatearTamano(1048576)],
  chip: [detalleChip({code: "a\\nb\\n"}), detalleChip({completo: "x", desde: 120, hasta: 160, code: "a\\nb"}), rangoTexto({completo: "x", desde: null, hasta: null})],
  saltos: normalizarSaltos("a\\r\\nb\\rc")
})`, ctx);
process.stdout.write(r);
"""


@unittest.skipUnless(NODE, "node no esta instalado")
class TestFuncionesPuras(unittest.TestCase):
    """Funciones puras de rangos.js ejecutadas con node (sin DOM)."""

    @classmethod
    def setUpClass(cls):
        ruta = os.path.join(str(WEB_DIR), "rangos.js")
        salida = subprocess.run(
            [NODE, "-e", SCRIPT_NODE, ruta],
            capture_output=True, text=True, timeout=30, check=True,
        )
        cls.r = json.loads(salida.stdout)

    def test_contar_lineas(self):
        self.assertEqual(self.r["lineas"], [0, 1, 1, 2, 2])

    def test_nombre_base_sin_carpetas(self):
        self.assertEqual(self.r["base"], ["C.kt", "C.kt", "C.kt"])

    def test_extensiones(self):
        self.assertEqual(self.r["ext"], [True, True, False, False, False])

    def test_carpetas_ignoradas(self):
        self.assertEqual(
            self.r["ign"], [True, True, False, False, True, True, False]
        )

    def test_segmento(self):
        self.assertEqual(self.r["seg"], ["b\nc", "b", "a\nb"])

    def test_rango(self):
        rango = self.r["rango"]
        self.assertEqual(rango[0], {"desde": None, "hasta": None})
        self.assertEqual(rango[1], {"desde": None, "hasta": None})
        self.assertEqual(rango[2], {"desde": 3, "hasta": 10})
        self.assertEqual(rango[3], {"desde": 1, "hasta": 4})
        for i in range(4, 8):
            self.assertIn("error", rango[i])

    def test_formato_y_chip(self):
        self.assertEqual(self.r["tam"], ["10 B", "2.0 KB", "1.00 MB"])
        self.assertEqual(
            self.r["chip"], ["2 lineas", "120-160 (2 lineas)", ""]
        )
        self.assertEqual(self.r["saltos"], "a\nb\nc")


if __name__ == "__main__":
    unittest.main()
