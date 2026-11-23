"""Parser de markdown de la pagina (web/markdown.js), corrido con node.

La funcion pura parsearMarkdown devuelve un arbol (JSON), nunca HTML.
Los tests se saltan si node is not installed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest

from codeveil.server import STATIC_FILES, WEB_DIR

NODE = shutil.which("node")

NODE_SCRIPT = r"""
const fs = require("fs");
const vm = require("vm");
const ctx = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
const casos = JSON.parse(fs.readFileSync(0, "utf8"));
ctx.casos = casos;
process.stdout.write(vm.runInContext("JSON.stringify(casos.map(parsearMarkdown))", ctx));
"""


def text_node(v):
    return {"t": "texto", "v": v}


def paragraph(*c):
    return {"t": "p", "c": list(c)}


BR = {"t": "br"}


class TestMarkdownStatic(unittest.TestCase):
    def test_served_and_without_html(self):
        self.assertIn("markdown.js", STATIC_FILES)
        with open(os.path.join(str(WEB_DIR), "markdown.js"), encoding="utf-8") as h:
            codigo = h.read()
        self.assertNotIn("innerHTML", codigo)
        self.assertNotIn("outerHTML", codigo)
        self.assertNotIn("insertAdjacentHTML", codigo)
        self.assertNotIn("document.write", codigo)


@unittest.skipUnless(NODE, "node is not installed")
class TestMarkdownParser(unittest.TestCase):
    """parsearMarkdown con entradas tipicas de una respuesta."""

    def parse(self, *casos):
        ruta = os.path.join(str(WEB_DIR), "markdown.js")
        salida = subprocess.run(
            [NODE, "-e", NODE_SCRIPT, ruta], input=json.dumps(list(casos)),
            capture_output=True, text=True, timeout=30, check=True,
        )
        return json.loads(salida.stdout)

    def one(self, caso):
        return self.parse(caso)[0]

    def test_paragraphs_and_breaks(self):
        self.assertEqual(self.one("hola\nmundo\n\notro"), [
            paragraph(text_node("hola"), BR, text_node("mundo")),
            paragraph(text_node("otro")),
        ])
        self.assertEqual(self.parse("", "\n\n"), [[], []])

    def test_headings(self):
        self.assertEqual(self.one("# Uno\n## Dos ##\n### Tres\n#### Cuatro\n#sin"), [
            {"t": "h", "nivel": 1, "c": [text_node("Uno")]},
            {"t": "h", "nivel": 2, "c": [text_node("Dos")]},
            {"t": "h", "nivel": 3, "c": [text_node("Tres")]},
            paragraph(text_node("#### Cuatro"), BR, text_node("#sin")),
        ])

    def test_lists(self):
        arbol = self.one("- a\n- b\n  sigue\n* c\n\n3. x\n4) y\n- z")
        self.assertEqual(arbol, [
            {"t": "ul", "items": [[text_node("a")], [text_node("b"), BR, text_node("sigue")], [text_node("c")]]},
            {"t": "ol", "inicio": 3, "items": [[text_node("x")], [text_node("y")]]},
            {"t": "ul", "items": [[text_node("z")]]},
        ])

    def test_list_after_paragraph_and_paragraph_after_list(self):
        self.assertEqual(self.one("Pasos:\n1. one\nfin"), [
            paragraph(text_node("Pasos:")),
            {"t": "ol", "inicio": 1, "items": [[text_node("one")]]},
            paragraph(text_node("fin")),
        ])

    def test_inline(self):
        arbol = self.one("usa `fn(a*b)` y **muy *importante* hoy** o *cursiva*")
        self.assertEqual(arbol, [paragraph(
            text_node("usa "), {"t": "code", "v": "fn(a*b)"}, text_node(" y "),
            {"t": "strong", "c": [
                text_node("muy "), {"t": "em", "c": [text_node("importante")]}, text_node(" hoy"),
            ]},
            text_node(" o "), {"t": "em", "c": [text_node("cursiva")]},
        )])

    def test_code_with_backticks_and_spaces(self):
        self.assertEqual(self.one("`` a`b ``"), [paragraph({"t": "code", "v": "a`b"})])

    def test_unrecognized_stays_plain(self):
        casos = self.parse(
            "2 * 3 * 4", "**sin cierre", "`sin cierre", "** separado **",
            "<b>html</b> &amp;", "> cita\n---", "a_b_c y __x__",
        )
        self.assertEqual(casos[0], [paragraph(text_node("2 * 3 * 4"))])
        self.assertEqual(casos[1], [paragraph(text_node("**sin cierre"))])
        self.assertEqual(casos[2], [paragraph(text_node("`sin cierre"))])
        self.assertEqual(casos[3], [paragraph(text_node("** separado **"))])
        self.assertEqual(casos[4], [paragraph(text_node("<b>html</b> &amp;"))])
        self.assertEqual(casos[5], [paragraph(text_node("> cita"), BR, text_node("---"))])
        self.assertEqual(casos[6], [paragraph(text_node("a_b_c y __x__"))])

    def test_crlf_and_elements_in_heading_and_list(self):
        arbol = self.one("## Cambio en `fn1`\r\n- **Cls1**: listo?")
        self.assertEqual(arbol, [
            {"t": "h", "nivel": 2, "c": [text_node("Cambio en "), {"t": "code", "v": "fn1"}]},
            {"t": "ul", "items": [[{"t": "strong", "c": [text_node("Cls1")]}, text_node(": listo?")]]},
        ])


if __name__ == "__main__":
    unittest.main()
