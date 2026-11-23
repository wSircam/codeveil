"""Arranque guiado: estado vacio sin proveedor/modelo/key, cuadro deshabilitado,
guia con todo listo y `key_configurada` en /api/config (sin exponer la key)."""

import json
import os
import re
import shutil
import subprocess
import unittest
from unittest import mock

from codeveil.server import STATIC_FILES, WEB_DIR

from test_settings import BaseSettings, provider_payload, settings_payload
from test_api import KEY

NODE = shutil.which("node")


def read_web(nombre):
    with open(os.path.join(str(WEB_DIR), nombre), encoding="utf-8") as handle:
        return handle.read()


def function_body(js, nombre):
    inicio = re.search(r"(async )?function %s\(" % nombre, js).start()
    return js[inicio:js.index("\n}\n", inicio)]


# arranque.js solo, con un DOM minimo: lo que tocan las funciones de la prueba.
NODE_SCRIPT = r"""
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


@unittest.skipUnless(NODE, "node is not installed")
class TestLogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        salida = subprocess.run(
            [NODE, "-e", NODE_SCRIPT, os.path.join(str(WEB_DIR), "arranque.js")],
            capture_output=True, text=True, timeout=30, check=True,
        )
        cls.r = json.loads(salida.stdout)

    def test_diagnosis(self):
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

    def test_settings_targets(self):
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
        self.assertIn("arranque.js", STATIC_FILES)
        self.assertIn('src="/static/arranque.js"', read_web("index.html"))

    def test_aviso_accesible(self):
        html = read_web("index.html")
        self.assertRegex(html, r'<p id="arranque-aviso"[^>]*role="status"[^>]*aria-live="polite"')

    def test_settings_accepts_target(self):
        js = read_web("ajustes.js")
        self.assertIn("async function abrirAjustes(destino)", js)
        self.assertIn("irADestinoAjustes(destino)", function_body(js, "abrirAjustes"))

    def test_vuelve_a_consultar_al_cerrar_y_al_guardar_key(self):
        self.assertIn('"close"', function_body(read_web("arranque.js"), "iniciarArranque"))
        self.assertIn("refrescarArranque", function_body(read_web("ajustes_prov.js"), "guardarKey"))
        self.assertIn("iniciarArranque()", read_web("app.js"))

    def test_borrador_usa_la_zona_vacia_y_bloquea_botones(self):
        self.assertIn("nodoArranque()", function_body(read_web("linea.js"), "renderLineaTiempo"))
        botones = function_body(read_web("chats.js"), "actualizarBotones")
        self.assertIn("bloqueoArranque()", botones)
        self.assertIn("aplicarCuadroArranque()", botones)


class TestServer(BaseSettings):
    def page_config(self):
        return self.call("GET", "/api/config")

    def test_without_providers(self):
        self.assertEqual(self.page_config()["providers"], [])

    def test_key_configured_without_exposing_the_key(self):
        self.save(settings_payload(provider_payload("fake"), provider_payload("other")))
        with mock.patch.dict(os.environ, {}, clear=False):
            for name in ("FAKE", "OTHER"):
                os.environ.pop("CODEVEIL_API_KEY_" + name, None)
            data = {p["name"]: p for p in self.page_config()["providers"]}
            self.assertIs(data["fake"]["key_configured"], False)
            self.assertIs(data["other"]["key_configured"], False)
            self.call("POST", "/api/settings/key", {"provider": "fake", "key": KEY})
            data = {p["name"]: p for p in self.page_config()["providers"]}
            self.assertIs(data["fake"]["key_configured"], True)
            self.assertIs(data["other"]["key_configured"], False)
            # Only a boolean: no part of the key comes out.
            for fragment in (KEY, KEY[-4:], KEY[:8]):
                self.assertNotIn(fragment, self.responses_text)
            self.call("DELETE", "/api/settings/key/fake")
            self.assertIs(self.page_config()["providers"][0]["key_configured"], False)

    def test_key_from_environment_variable(self):
        self.save(settings_payload(provider_payload("fake")))
        with mock.patch.dict(os.environ, {"CODEVEIL_API_KEY_FAKE": KEY}):
            self.assertIs(self.page_config()["providers"][0]["key_configured"], True)
            self.assertNotIn(KEY, self.responses_text)


if __name__ == "__main__":
    unittest.main()
