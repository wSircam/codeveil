"""Tokens icon next to the model and send box that is emptied on send.

These tests read the web files, which keep their old names and Spanish
texts until the frontend migration."""

import json
import os
import re
import shutil
import subprocess
import unittest

from codeveil.server import WEB_DIR

NODE = shutil.which("node")


def read_web(nombre):
    with open(os.path.join(str(WEB_DIR), nombre), encoding="utf-8") as handle:
        return handle.read()


def function_body(js, nombre):
    inicio = re.search(r"(async )?function %s\(" % nombre, js).start()
    fin = js.index("\n}\n", inicio)
    return js[inicio:fin]


NODE_SCRIPT = r"""
const fs = require("fs");
const vm = require("vm");
const ctx = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
vm.runInContext(fs.readFileSync(process.argv[2], "utf8"), ctx);
console.log(vm.runInContext(`JSON.stringify({
  compacto: [0, 950, 1000, 5400, 9960, 40120, 999999, 1200000].map(compactarTokens),
  resumen: [resumenTokens({entrada: 5400, salida: 6900}), resumenTokens(null)],
  desglose: desgloseTokens({turns: [
    {role: "mensaje"}, {role: "respuesta", tokens: {entrada: 10, salida: 2}},
    {role: "mensaje"}, {role: "respuesta"},
    {role: "mensaje"}, {role: "respuesta", tokens: {entrada: 30, salida: 3}},
  ]}),
  restaurado: [
    textoRestaurado("", "hola"),
    textoRestaurado("  \\n", "hola"),
    textoRestaurado("hola", "hola"),
    textoRestaurado("otra cosa", "hola"),
  ],
})`, ctx));
"""


class TestPure(unittest.TestCase):
    @unittest.skipUnless(NODE, "node is not installed")
    def test_pure_functions(self):
        salida = subprocess.run(
            [NODE, "-e", NODE_SCRIPT,
             os.path.join(str(WEB_DIR), "core.js"), os.path.join(str(WEB_DIR), "preview.js")],
            capture_output=True, check=True,
        ).stdout.decode("utf-8")
        datos = json.loads(salida)
        self.assertEqual(datos["compacto"],
                         ["0", "950", "1k", "5.4k", "10k", "40k", "1M", "1.2M"])
        self.assertEqual(datos["resumen"], ["5.4k / 6.9k", ""])
        self.assertEqual(datos["desglose"], [
            {"numero": 1, "tokens": {"entrada": 10, "salida": 2}},
            {"numero": 2, "tokens": None},
            {"numero": 3, "tokens": {"entrada": 30, "salida": 3}},
        ])
        self.assertEqual(datos["restaurado"], ["hola", "hola", "hola", "hola\n\notra cosa"])


class TestTokensStatic(unittest.TestCase):
    def test_accessible_button_next_to_the_selector(self):
        html = read_web("index.html")
        fila = html[html.index('class="fila-modelo"'):]
        fila = fila[:fila.index('id="popover-tokens"')]
        self.assertIn('id="selector-modelo"', fila)
        self.assertIn('id="btn-tokens"', fila)
        self.assertIn('aria-label="Consumo de tokens"', fila)
        self.assertIn('aria-expanded="false"', fila)
        self.assertIn('role="dialog"', html)

    def test_esc_click_outside_and_focus(self):
        js = read_web("chats.js")
        self.assertIn('evento.key === "Escape"', js)
        self.assertIn("cerrarTokens(true)", js)
        self.assertIn("$(\"btn-tokens\").focus()", js)
        self.assertIn("contains(evento.target)", js)
        self.assertIn("iniciarTokens();", read_web("app.js"))

    def test_without_chat_it_is_disabled(self):
        cuerpo = function_body(read_web("chats.js"), "actualizarTokens")
        self.assertIn("boton.disabled = !total", cuerpo)
        self.assertIn("Sin datos de tokens todavia", cuerpo)

    def test_popover_conversation_level_only(self):
        js = read_web("chats.js")
        cuerpo = function_body(js, "renderTokens")
        for texto in ("Entrada", "Salida", "Total", "parcial"):
            self.assertIn(texto, cuerpo)
        for texto in ("Contexto actual", "reenvia el historial"):
            self.assertNotIn(texto, cuerpo)
        self.assertNotIn("Por respuesta", cuerpo)
        css = read_web("style.css")
        for clase in ("tokens-lista", "tokens-turno-fila", "tokens-barra", "tokens-rotulo", "tokens-cifras"):
            self.assertNotIn(clase, css)
            self.assertNotIn(clase, js)
        # No token figure per message in the timeline.
        self.assertNotIn("textoTokens(turno.tokens", read_web("preview.js"))

    def test_fields_not_resizable(self):
        css = read_web("style.css")
        self.assertNotIn("resize: vertical", css)
        self.assertRegex(css, r"(?m)^textarea \{[^}]*resize: none;")
        self.assertIn("resize: none;", css[css.index("#mensaje {"):])

    def test_goal_only_in_edit(self):
        html = read_web("index.html")
        self.assertNotIn("nuevo-objetivo", html)
        self.assertNotIn("nuevo-objetivo", read_web("app.js"))
        self.assertIn('id="editar-objetivo"', html)
        self.assertIn("Objetivo (opcional)", html)


class TestSendStatic(unittest.TestCase):
    def test_send_empties_the_box_after_showing_the_message(self):
        cuerpo = function_body(read_web("preview.js"), "enviar")
        self.assertLess(cuerpo.index("mostrarPendiente("), cuerpo.index("vaciarCuadroDeEnvio()"))
        self.assertLess(cuerpo.index("vaciarCuadroDeEnvio()"), cuerpo.index("await api("))
        # On success the box is no longer touched (it could erase new text).
        self.assertNotIn('$("mensaje").value = ""', cuerpo)

    def test_review_does_not_empty(self):
        js = read_web("preview.js")
        self.assertNotIn("vaciarCuadroDeEnvio", function_body(js, "revisar"))
        self.assertNotIn("vaciarCuadroDeEnvio", function_body(js, "enviarDirecto"))

    def test_failures_return_the_send_to_the_box(self):
        js = read_web("preview.js")
        self.assertIn("fallarPendiente(mensaje, reintentar, restaurarEnvio)", js)
        self.assertIn("fallarPendiente(fugas, null, restaurarEnvio)", js)
        enviar = function_body(js, "enviar")
        for rama in ("mostrarConflictos(datos.conflicts)", "abrirDialogoRecrear(datos)"):
            antes = enviar[:enviar.index(rama)]
            self.assertTrue(antes.rstrip().endswith("restaurarEnvio();"), rama)
        self.assertIn("alEditar()", read_web("linea.js"))


if __name__ == "__main__":
    unittest.main()
