"""Parser de markdown de la pagina (web/markdown.js), corrido con node.

La funcion pura parsearMarkdown devuelve un arbol (JSON), nunca HTML.
Los tests se saltan si node no esta instalado.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest

from ofuscador.server import ESTATICOS, WEB_DIR

NODE = shutil.which("node")

SCRIPT_NODE = r"""
const fs = require("fs");
const vm = require("vm");
const ctx = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
const casos = JSON.parse(fs.readFileSync(0, "utf8"));
ctx.casos = casos;
process.stdout.write(vm.runInContext("JSON.stringify(casos.map(parsearMarkdown))", ctx));
"""


def texto(v):
    return {"t": "texto", "v": v}


def parrafo(*c):
    return {"t": "p", "c": list(c)}


BR = {"t": "br"}


class TestMarkdownEstatico(unittest.TestCase):
    def test_servido_y_sin_html(self):
        self.assertIn("markdown.js", ESTATICOS)
        with open(os.path.join(str(WEB_DIR), "markdown.js"), encoding="utf-8") as h:
            codigo = h.read()
        self.assertNotIn("innerHTML", codigo)
        self.assertNotIn("outerHTML", codigo)
        self.assertNotIn("insertAdjacentHTML", codigo)
        self.assertNotIn("document.write", codigo)


@unittest.skipUnless(NODE, "node no esta instalado")
class TestParserMarkdown(unittest.TestCase):
    """parsearMarkdown con entradas tipicas de una respuesta."""

    def parsear(self, *casos):
        ruta = os.path.join(str(WEB_DIR), "markdown.js")
        salida = subprocess.run(
            [NODE, "-e", SCRIPT_NODE, ruta], input=json.dumps(list(casos)),
            capture_output=True, text=True, timeout=30, check=True,
        )
        return json.loads(salida.stdout)

    def uno(self, caso):
        return self.parsear(caso)[0]

    def test_parrafos_y_saltos(self):
        self.assertEqual(self.uno("hola\nmundo\n\notro"), [
            parrafo(texto("hola"), BR, texto("mundo")),
            parrafo(texto("otro")),
        ])
        self.assertEqual(self.parsear("", "\n\n"), [[], []])

    def test_titulos(self):
        self.assertEqual(self.uno("# Uno\n## Dos ##\n### Tres\n#### Cuatro\n#sin"), [
            {"t": "h", "nivel": 1, "c": [texto("Uno")]},
            {"t": "h", "nivel": 2, "c": [texto("Dos")]},
            {"t": "h", "nivel": 3, "c": [texto("Tres")]},
            parrafo(texto("#### Cuatro"), BR, texto("#sin")),
        ])

    def test_listas(self):
        arbol = self.uno("- a\n- b\n  sigue\n* c\n\n3. x\n4) y\n- z")
        self.assertEqual(arbol, [
            {"t": "ul", "items": [[texto("a")], [texto("b"), BR, texto("sigue")], [texto("c")]]},
            {"t": "ol", "inicio": 3, "items": [[texto("x")], [texto("y")]]},
            {"t": "ul", "items": [[texto("z")]]},
        ])

    def test_lista_tras_parrafo_y_parrafo_tras_lista(self):
        self.assertEqual(self.uno("Pasos:\n1. uno\nfin"), [
            parrafo(texto("Pasos:")),
            {"t": "ol", "inicio": 1, "items": [[texto("uno")]]},
            parrafo(texto("fin")),
        ])

    def test_en_linea(self):
        arbol = self.uno("usa `fn(a*b)` y **muy *importante* hoy** o *cursiva*")
        self.assertEqual(arbol, [parrafo(
            texto("usa "), {"t": "code", "v": "fn(a*b)"}, texto(" y "),
            {"t": "strong", "c": [
                texto("muy "), {"t": "em", "c": [texto("importante")]}, texto(" hoy"),
            ]},
            texto(" o "), {"t": "em", "c": [texto("cursiva")]},
        )])

    def test_codigo_con_backticks_y_espacios(self):
        self.assertEqual(self.uno("`` a`b ``"), [parrafo({"t": "code", "v": "a`b"})])

    def test_no_reconocido_queda_plano(self):
        casos = self.parsear(
            "2 * 3 * 4", "**sin cierre", "`sin cierre", "** separado **",
            "<b>html</b> &amp;", "> cita\n---", "a_b_c y __x__",
        )
        self.assertEqual(casos[0], [parrafo(texto("2 * 3 * 4"))])
        self.assertEqual(casos[1], [parrafo(texto("**sin cierre"))])
        self.assertEqual(casos[2], [parrafo(texto("`sin cierre"))])
        self.assertEqual(casos[3], [parrafo(texto("** separado **"))])
        self.assertEqual(casos[4], [parrafo(texto("<b>html</b> &amp;"))])
        self.assertEqual(casos[5], [parrafo(texto("> cita"), BR, texto("---"))])
        self.assertEqual(casos[6], [parrafo(texto("a_b_c y __x__"))])

    def test_crlf_y_elementos_en_titulo_y_lista(self):
        arbol = self.uno("## Cambio en `fn1`\r\n- **Cls1**: listo?")
        self.assertEqual(arbol, [
            {"t": "h", "nivel": 2, "c": [texto("Cambio en "), {"t": "code", "v": "fn1"}]},
            {"t": "ul", "items": [[{"t": "strong", "c": [texto("Cls1")]}, texto(": listo?")]]},
        ])


if __name__ == "__main__":
    unittest.main()
