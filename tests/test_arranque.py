"""Arranque guiado: estado vacio sin proveedor/modelo/key, cuadro deshabilitado,
guia con todo listo y `key_configurada` en /api/config (sin exponer la key)."""

import json
import os
import re
import shutil
import subprocess
import unittest
from unittest import mock

from ofuscador.server import ESTATICOS, WEB_DIR

from test_ajustes import BaseAjustes, ajustes, proveedor
from test_api import KEY

NODE = shutil.which("node")


def leer_web(nombre):
    with open(os.path.join(str(WEB_DIR), nombre), encoding="utf-8") as handle:
        return handle.read()


def cuerpo_funcion(js, nombre):
    inicio = re.search(r"(async )?function %s\(" % nombre, js).start()
    return js[inicio:js.index("\n}\n", inicio)]


# arranque.js solo, con un DOM minimo: lo que tocan las funciones de la prueba.
SCRIPT_NODE = r"""
const fs = require("fs");
const vm = require("vm");
function nodo(tag) {
  return { tag, hijos: [], clase: "", texto: "", disabled: false, placeholder: "",
    appendChild(h) { this.hijos.push(h); return h; }, addEventListener() {} };
}
const area = nodo("textarea");
const aviso = nodo("p");
const ctx = {
  console, area, aviso,
  estado: { config: null, chat: null },
  $: (id) => ({ mensaje: area, "arranque-aviso": aviso, "selector-modelo": { value: "" } }[id]),
  crear: (tag, texto, clase) => { const n = nodo(tag); n.texto = texto || ""; n.clase = clase || ""; return n; },
  modeloElegido: () => ({ proveedor: null, modelo: null }),
  abrirAjustes: () => Promise.resolve(),
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
const r = vm.runInContext(`(function () {
  var mod = [{ id: "m", nombre: "M" }];
  var ok = { nombre: "a", modelos: mod, key_configurada: true };
  var sinKey = { nombre: "b", modelos: mod, key_configurada: false };
  var vacio = { nombre: "c", modelos: [], key_configurada: true };
  function tipo(config, elegido) { return diagnosticoArranque(config, elegido).tipo; }
  var diag = {
    nulo: tipo(null),
    sinProv: tipo({ proveedores: [] }),
    sinModelos: tipo({ proveedores: [vacio] }),
    sinKey: diagnosticoArranque({ proveedores: [sinKey], modelo_por_defecto: { proveedor: "b", modelo: "m" } }),
    listo: tipo({ proveedores: [ok], modelo_por_defecto: { proveedor: "a", modelo: "m" } }),
    viejo: tipo({ proveedores: [{ nombre: "a", modelos: mod }] }),
    elegidoSinKey: tipo({ proveedores: [ok, sinKey], modelo_por_defecto: { proveedor: "a" } }, { proveedor: "b" }),
    elegidoOk: tipo({ proveedores: [ok, sinKey], modelo_por_defecto: { proveedor: "b" } }, { proveedor: "a" }),
    defectoInexistente: tipo({ proveedores: [ok], modelo_por_defecto: { proveedor: "zz" } }),
    saltaVacio: diagnosticoArranque({ proveedores: [vacio, sinKey] }).proveedor
  };
  var destinos = [
    destinoAjustesArranque({ tipo: "sin_proveedores" }),
    destinoAjustesArranque({ tipo: "sin_modelos", proveedor: "c" }),
    destinoAjustesArranque({ tipo: "sin_key", proveedor: "b" })
  ];
  function cuadro(chat, config) {
    estado.chat = chat; estado.config = config;
    aplicarCuadroArranque();
    return { deshabilitado: area.disabled, placeholder: area.placeholder, aviso: aviso.textContent };
  }
  var borrador = { borrador: true, turns: [] };
  var cuadros = [
    cuadro(borrador, { proveedores: [] }),
    cuadro(borrador, { proveedores: [sinKey] }),
    cuadro(borrador, { proveedores: [ok] }),
    cuadro({ id: "a1", turns: [] }, { proveedores: [sinKey] })
  ];
  estado.chat = borrador; estado.config = { proveedores: [sinKey] };
  var falta = nodoArranque();
  estado.config = { proveedores: [ok] };
  var guia = nodoArranque();
  return { diag: diag, destinos: destinos, cuadros: cuadros,
    falta: { clase: falta.clase, titulo: falta.hijos[0].texto, boton: falta.hijos[2].texto, id: falta.hijos[2].id },
    guia: { clase: guia.clase, pasos: guia.hijos[1].hijos.map(function (n) { return n.texto; }) } };
})()`, ctx);
console.log(JSON.stringify(r));
"""


@unittest.skipUnless(NODE, "node no esta instalado")
class TestLogica(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        salida = subprocess.run(
            [NODE, "-e", SCRIPT_NODE, os.path.join(str(WEB_DIR), "arranque.js")],
            capture_output=True, text=True, timeout=30, check=True,
        )
        cls.r = json.loads(salida.stdout)

    def test_diagnostico(self):
        d = self.r["diag"]
        self.assertEqual(d["nulo"], "listo")
        self.assertEqual(d["sinProv"], "sin_proveedores")
        self.assertEqual(d["sinModelos"], "sin_modelos")
        self.assertEqual(d["sinKey"]["tipo"], "sin_key")
        self.assertEqual(d["sinKey"]["titulo"], "Falta la API key de b")
        self.assertEqual(d["listo"], "listo")
        self.assertEqual(d["viejo"], "listo")
        self.assertEqual(d["elegidoSinKey"], "sin_key")
        self.assertEqual(d["elegidoOk"], "listo")
        self.assertEqual(d["defectoInexistente"], "listo")
        self.assertEqual(d["saltaVacio"], "b")

    def test_destinos_de_ajustes(self):
        nuevo, modelos, key = self.r["destinos"]
        self.assertEqual(nuevo, {"seccion": "proveedores", "nuevo": True})
        self.assertEqual(modelos, {"seccion": "proveedores", "proveedor": "c", "key": False})
        self.assertEqual(key, {"seccion": "proveedores", "proveedor": "b", "key": True})

    def test_cuadro_de_escritura(self):
        sin_prov, sin_key, listo, chat = self.r["cuadros"]
        for bloqueado in (sin_prov, sin_key):
            self.assertTrue(bloqueado["deshabilitado"])
            self.assertEqual(bloqueado["placeholder"], "Configura un proveedor en Ajustes para escribir")
        self.assertIn("Configura un proveedor", sin_prov["aviso"])
        self.assertEqual(sin_key["aviso"], "Falta la API key de b")
        self.assertFalse(listo["deshabilitado"])
        self.assertIn("Escribe tu pregunta o adjunta archivos", listo["placeholder"])
        self.assertEqual(listo["aviso"], "Listo: ya puedes escribir.")
        # Un chat creado no se bloquea.
        self.assertFalse(chat["deshabilitado"])
        self.assertIn("Escribe lo que le diras", chat["placeholder"])

    def test_zona_vacia(self):
        falta, guia = self.r["falta"], self.r["guia"]
        self.assertEqual(falta["titulo"], "Falta la API key de b")
        self.assertEqual(falta["boton"], "Agregar API key")
        self.assertEqual(falta["id"], "btn-arranque")
        self.assertEqual(len(guia["pasos"]), 3)
        self.assertIn("Revisar", guia["pasos"][1])
        self.assertIn("Enviar", guia["pasos"][2])


class TestCableado(unittest.TestCase):
    def test_archivo_servido_y_cargado(self):
        self.assertIn("arranque.js", ESTATICOS)
        self.assertIn('src="/static/arranque.js"', leer_web("index.html"))

    def test_aviso_accesible(self):
        html = leer_web("index.html")
        self.assertRegex(html, r'<p id="arranque-aviso"[^>]*role="status"[^>]*aria-live="polite"')

    def test_ajustes_acepta_destino(self):
        js = leer_web("ajustes.js")
        self.assertIn("async function abrirAjustes(destino)", js)
        self.assertIn("irADestinoAjustes(destino)", cuerpo_funcion(js, "abrirAjustes"))

    def test_vuelve_a_consultar_al_cerrar_y_al_guardar_key(self):
        self.assertIn('"close"', cuerpo_funcion(leer_web("arranque.js"), "iniciarArranque"))
        self.assertIn("refrescarArranque", cuerpo_funcion(leer_web("ajustes_prov.js"), "guardarKey"))
        self.assertIn("iniciarArranque()", leer_web("app.js"))

    def test_borrador_usa_la_zona_vacia_y_bloquea_botones(self):
        self.assertIn("nodoArranque()", cuerpo_funcion(leer_web("linea.js"), "renderLineaTiempo"))
        botones = cuerpo_funcion(leer_web("chats.js"), "actualizarBotones")
        self.assertIn("bloqueoArranque()", botones)
        self.assertIn("aplicarCuadroArranque()", botones)


class TestServidor(BaseAjustes):
    def config_pagina(self):
        return self.pedir("GET", "/api/config")

    def test_sin_proveedores(self):
        self.assertEqual(self.config_pagina()["proveedores"], [])

    def test_key_configurada_sin_exponer_la_key(self):
        self.guardar(ajustes(proveedor("falso"), proveedor("otro")))
        with mock.patch.dict(os.environ, {}, clear=False):
            for nombre in ("FALSO", "OTRO"):
                os.environ.pop("OFUSCADOR_API_KEY_" + nombre, None)
            datos = {p["nombre"]: p for p in self.config_pagina()["proveedores"]}
            self.assertIs(datos["falso"]["key_configurada"], False)
            self.assertIs(datos["otro"]["key_configurada"], False)
            self.pedir("POST", "/api/ajustes/key", {"proveedor": "falso", "key": KEY})
            datos = {p["nombre"]: p for p in self.config_pagina()["proveedores"]}
            self.assertIs(datos["falso"]["key_configurada"], True)
            self.assertIs(datos["otro"]["key_configurada"], False)
            # Solo un booleano: ninguna parte de la key sale.
            for fragmento in (KEY, KEY[-4:], KEY[:8]):
                self.assertNotIn(fragmento, self.texto_respuestas)
            self.pedir("DELETE", "/api/ajustes/key/falso")
            self.assertIs(self.config_pagina()["proveedores"][0]["key_configurada"], False)

    def test_key_por_variable_de_entorno(self):
        self.guardar(ajustes(proveedor("falso")))
        with mock.patch.dict(os.environ, {"OFUSCADOR_API_KEY_FALSO": KEY}):
            self.assertIs(self.config_pagina()["proveedores"][0]["key_configurada"], True)
            self.assertNotIn(KEY, self.texto_respuestas)


if __name__ == "__main__":
    unittest.main()
