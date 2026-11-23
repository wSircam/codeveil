"""Icono de tokens junto al modelo y cuadro de envio que se vacia al enviar."""

import json
import os
import re
import shutil
import subprocess
import unittest

from ofuscador.server import WEB_DIR

NODE = shutil.which("node")


def leer_web(nombre):
    with open(os.path.join(str(WEB_DIR), nombre), encoding="utf-8") as handle:
        return handle.read()


def cuerpo_funcion(js, nombre):
    inicio = re.search(r"(async )?function %s\(" % nombre, js).start()
    fin = js.index("\n}\n", inicio)
    return js[inicio:fin]


SCRIPT_NODE = r"""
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


class TestPuras(unittest.TestCase):
    @unittest.skipUnless(NODE, "node no esta instalado")
    def test_funciones_puras(self):
        salida = subprocess.run(
            [NODE, "-e", SCRIPT_NODE,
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


class TestEstaticoTokens(unittest.TestCase):
    def test_boton_accesible_junto_al_selector(self):
        html = leer_web("index.html")
        fila = html[html.index('class="fila-modelo"'):]
        fila = fila[:fila.index('id="popover-tokens"')]
        self.assertIn('id="selector-modelo"', fila)
        self.assertIn('id="btn-tokens"', fila)
        self.assertIn('aria-label="Consumo de tokens"', fila)
        self.assertIn('aria-expanded="false"', fila)
        self.assertIn('role="dialog"', html)

    def test_esc_clic_fuera_y_foco(self):
        js = leer_web("chats.js")
        self.assertIn('evento.key === "Escape"', js)
        self.assertIn("cerrarTokens(true)", js)
        self.assertIn("$(\"btn-tokens\").focus()", js)
        self.assertIn("contains(evento.target)", js)
        self.assertIn("iniciarTokens();", leer_web("app.js"))

    def test_sin_chat_queda_deshabilitado(self):
        cuerpo = cuerpo_funcion(leer_web("chats.js"), "actualizarTokens")
        self.assertIn("boton.disabled = !total", cuerpo)
        self.assertIn("Sin datos de tokens todavia", cuerpo)

    def test_popover_solo_nivel_conversacion(self):
        js = leer_web("chats.js")
        cuerpo = cuerpo_funcion(js, "renderTokens")
        for texto in ("Entrada", "Salida", "Total", "parcial"):
            self.assertIn(texto, cuerpo)
        for texto in ("Contexto actual", "reenvia el historial"):
            self.assertNotIn(texto, cuerpo)
        self.assertNotIn("Por respuesta", cuerpo)
        css = leer_web("style.css")
        for clase in ("tokens-lista", "tokens-turno-fila", "tokens-barra", "tokens-rotulo", "tokens-cifras"):
            self.assertNotIn(clase, css)
            self.assertNotIn(clase, js)
        # Ninguna cifra de tokens por mensaje en la linea de tiempo.
        self.assertNotIn("textoTokens(turno.tokens", leer_web("preview.js"))

    def test_campos_sin_redimensionar(self):
        css = leer_web("style.css")
        self.assertNotIn("resize: vertical", css)
        self.assertRegex(css, r"(?m)^textarea \{[^}]*resize: none;")
        self.assertIn("resize: none;", css[css.index("#mensaje {"):])

    def test_objetivo_solo_en_editar(self):
        html = leer_web("index.html")
        self.assertNotIn("nuevo-objetivo", html)
        self.assertNotIn("nuevo-objetivo", leer_web("app.js"))
        self.assertIn('id="editar-objetivo"', html)
        self.assertIn("Objetivo (opcional)", html)


class TestEstaticoEnvio(unittest.TestCase):
    def test_enviar_vacia_el_cuadro_tras_mostrar_el_mensaje(self):
        cuerpo = cuerpo_funcion(leer_web("preview.js"), "enviar")
        self.assertLess(cuerpo.index("mostrarPendiente("), cuerpo.index("vaciarCuadroDeEnvio()"))
        self.assertLess(cuerpo.index("vaciarCuadroDeEnvio()"), cuerpo.index("await api("))
        # Al terminar bien ya no se toca el cuadro (podria borrar lo nuevo).
        self.assertNotIn('$("mensaje").value = ""', cuerpo)

    def test_revisar_no_vacia(self):
        js = leer_web("preview.js")
        self.assertNotIn("vaciarCuadroDeEnvio", cuerpo_funcion(js, "revisar"))
        self.assertNotIn("vaciarCuadroDeEnvio", cuerpo_funcion(js, "enviarDirecto"))

    def test_fallos_devuelven_el_envio_al_cuadro(self):
        js = leer_web("preview.js")
        self.assertIn("fallarPendiente(mensaje, reintentar, restaurarEnvio)", js)
        self.assertIn("fallarPendiente(fugas, null, restaurarEnvio)", js)
        enviar = cuerpo_funcion(js, "enviar")
        for rama in ("mostrarConflictos(datos.conflicts)", "abrirDialogoRecrear(datos)"):
            antes = enviar[:enviar.index(rama)]
            self.assertTrue(antes.rstrip().endswith("restaurarEnvio();"), rama)
        self.assertIn("alEditar()", leer_web("linea.js"))


if __name__ == "__main__":
    unittest.main()
