"""Ajustes por secciones (pestanas ARIA) y orden de la lista de chats.

Estructura del dialogo (index.html, estatico), funciones puras de
ajustes_nav.js, chats.js y linea.js ejecutadas con node (se saltan sin node).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest
from html.parser import HTMLParser

from codeveil.server import STATIC_FILES, WEB_DIR

SECCIONES = ("proveedores", "red", "chats", "appearance", "privacidad")
NODE = shutil.which("node")


def read_web(nombre: str) -> str:
    with open(os.path.join(str(WEB_DIR), nombre), "r", encoding="utf-8") as handle:
        return handle.read()


class Elements(HTMLParser):
    """Atributos de cada etiqueta, en orden, dentro de dialog-ajustes."""

    def __init__(self):
        super().__init__()
        self.dentro = False
        self.items = []

    def handle_starttag(self, tag, attrs):
        datos = dict(attrs)
        if tag == "dialog":
            self.dentro = datos.get("id") == "dialog-ajustes"
        if self.dentro:
            self.items.append((tag, datos))

    def handle_endtag(self, tag):
        if tag == "dialog":
            self.dentro = False


class TestDialogStructure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        analizador = Elements()
        analizador.feed(read_web("index.html"))
        cls.items = analizador.items
        cls.por_id = {d["id"]: (t, d) for t, d in cls.items if "id" in d}

    def test_tab_list(self):
        tipo, lista = self.por_id["aj-tabs-lista"]
        self.assertEqual(lista["role"], "tablist")
        self.assertTrue(lista.get("aria-label"))
        self.assertIn(lista["aria-orientation"], ("vertical", "horizontal"))

    def test_each_tab_points_to_its_panel(self):
        seleccionadas = 0
        for nombre in SECCIONES:
            _, pestana = self.por_id["aj-tab-" + nombre]
            _, panel = self.por_id["aj-panel-" + nombre]
            self.assertEqual(pestana["role"], "tab")
            self.assertEqual(pestana["type"], "button")
            self.assertEqual(pestana["aria-controls"], "aj-panel-" + nombre)
            self.assertEqual(panel["role"], "tabpanel")
            self.assertEqual(panel["aria-labelledby"], "aj-tab-" + nombre)
            self.assertEqual(panel.get("tabindex"), "0")
            activa = pestana["aria-selected"] == "true"
            seleccionadas += activa
            # Only the active one enters the tab order and is visible.
            self.assertEqual(pestana.get("tabindex") != "-1", activa)
            self.assertEqual("hidden" not in panel, activa)
        self.assertEqual(seleccionadas, 1)

    def test_no_more_tabs_or_panels(self):
        roles = [d.get("role") for _, d in self.items]
        self.assertEqual(roles.count("tab"), len(SECCIONES))
        self.assertEqual(roles.count("tabpanel"), len(SECCIONES))

    def test_each_field_lives_in_its_section(self):
        esperado = {
            "aj-proveedores": "proveedores", "btn-aj-agregar-prov": "proveedores",
            "aj-huerfanas": "proveedores", "aj-defecto": "red", "aj-timeout": "red",
            "aj-archivar": "chats", "aj-borrar": "chats", "aj-dias-nota": "chats",
            "aj-terminos": "privacidad", "aj-usuario": "privacidad",
        }
        seccion = None
        halladas = {}
        for _, datos in self.items:
            if datos.get("role") == "tabpanel":
                seccion = datos["id"][len("aj-panel-"):]
            if datos.get("id") in esperado:
                halladas[datos["id"]] = seccion
        self.assertEqual(halladas, esperado)

    def test_footer_and_notices_outside_the_panels(self):
        # Sin "Guardar ajustes" global (cada cambio se guarda en su
        # momento): el pie solo tiene "Cerrar" (btn-aj-cerrar-pie); ver
        # test_ajustes_tarjetas.py.
        for id_ in ("btn-aj-cerrar-pie", "btn-aj-cerrar", "aj-error",
                    "aj-estado", "aj-descartar",
                    "btn-aj-seguir", "btn-aj-descartar"):
            self.assertIn(id_, self.por_id)
        self.assertEqual(self.por_id["aj-error"][1]["role"], "alert")
        self.assertIn("hidden", self.por_id["aj-descartar"][1])

    def test_static_files_and_script_order(self):
        self.assertIn("ajustes_nav.js", STATIC_FILES)
        html = read_web("index.html")
        self.assertIn('src="/static/ajustes_nav.js"', html)
        self.assertLess(html.index("ajustes_nav.js"), html.index('/static/ajustes.js'))
        self.assertLess(html.index('/static/ajustes.js'), html.index("app.js"))

    def test_no_confirm_or_inner_html_and_animation_with_reduced_motion(self):
        js = read_web("ajustes_nav.js")
        for prohibido in ("innerHTML", "window.confirm", "confirm("):
            self.assertNotIn(prohibido, js)
        css = read_web("style.css")
        corte = css.index("prefers-reduced-motion: no-preference")
        self.assertNotIn(".aj-entra", css[:corte])
        self.assertIn(".aj-panel.aj-entra", css[corte:])
        js_aj = read_web("ajustes.js")
        self.assertIn("seleccionarSeccion", js_aj)
        self.assertIn("mostrarErrorEnSeccion", js_aj)


NODE_SCRIPT = r"""
const fs = require("fs");
const vm = require("vm");
const ctx = {};
vm.createContext(ctx);
for (const ruta of process.argv.slice(1)) {
  vm.runInContext(fs.readFileSync(ruta, "utf8"), ctx);
}
const r = vm.runInContext(`JSON.stringify({
  teclas: ["ArrowDown", "ArrowRight", "ArrowUp", "ArrowLeft", "Home", "End", "Tab", "a"]
    .map(t => [siguienteSeccion(0, 4, t), siguienteSeccion(3, 4, t), siguienteSeccion(2, 4, t)]),
  errores: [
    "dias para archivar: fuera de rango (1 a 3650)",
    "dias para borrar archivados: debe ser un numero",
    "timeout global: debe ser un numero",
    "modelo por defecto invalido",
    "el modelo por defecto no esta entre los configurados",
    "terminos sensibles: lista invalida",
    "nombres personales: lista invalida",
    "proveedor falso: nombre invalido (letras, digitos, - o _)",
    "proveedores: nombre repetido",
    "config.json esta mal formado",
    ""
  ].map(m => seccionDeError(m)),
  orden: [
    {id: "a", updated: "2026-01-02T00:00:00"}, {id: "b", updated: "2026-03-01T00:00:00"},
    {id: "c", updated: "2026-01-02T00:00:00"}, {id: "d"}
  ].sort(masRecienteActividad).map(c => c.id),
  vacio: [textoSinMensajes({status: "archivado"}), textoSinMensajes({status: "activo"}), textoSinMensajes(null)],
  tamano: [
    tamanoAjustesValido({ancho: 1400, alto: 900}, 1920, 1080),
    tamanoAjustesValido({ancho: 300, alto: 200}, 1920, 1080),
    tamanoAjustesValido({ancho: 3000, alto: 3000}, 1280, 800),
    tamanoAjustesValido(null, 1920, 1080),
    tamanoAjustesValido({ancho: "x", alto: 600}, 1920, 1080),
    tamanoAjustesValido({ancho: 800, alto: 600}, 500, 800)
  ]
})`, ctx);
process.stdout.write(r);
"""


@unittest.skipUnless(NODE, "node is not installed")
class TestPureFunctions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rutas = [os.path.join(str(WEB_DIR), n) for n in ("ajustes_nav.js", "chats.js", "linea.js")]
        salida = subprocess.run(
            [NODE, "-e", NODE_SCRIPT] + rutas,
            capture_output=True, text=True, timeout=30, check=True,
        )
        cls.r = json.loads(salida.stdout)

    def test_tab_keys(self):
        self.assertEqual(self.r["teclas"], [
            [1, 0, 3], [1, 0, 3], [3, 2, 1], [3, 2, 1],
            [0, 0, 0], [3, 3, 3], [None, None, None], [None, None, None],
        ])

    def test_error_leads_to_its_section(self):
        e = self.r["errores"]
        self.assertEqual(e[0], {"seccion": "chats", "campo": "aj-archivar"})
        self.assertEqual(e[1], {"seccion": "chats", "campo": "aj-borrar"})
        self.assertEqual(e[2], {"seccion": "red", "campo": "aj-timeout"})
        self.assertEqual(e[3]["seccion"], "red")
        self.assertEqual(e[4]["seccion"], "red")
        self.assertEqual(e[5], {"seccion": "privacidad", "campo": "aj-terminos"})
        self.assertEqual(e[6], {"seccion": "privacidad", "campo": "aj-usuario"})
        self.assertEqual(e[7], {"seccion": "proveedores", "campo": None})
        self.assertEqual(e[8], {"seccion": "proveedores", "campo": None})
        self.assertIsNone(e[9])
        self.assertIsNone(e[10])

    def test_active_by_last_activity(self):
        # Most recent first; with the same date, the larger id; without a date last.
        self.assertEqual(self.r["orden"], ["b", "c", "a", "d"])

    def test_empty_chat_text(self):
        archivado, activo, ninguno = self.r["vacio"]
        self.assertEqual(archivado, "Chat archivado sin mensajes.")
        self.assertIn("Escribe abajo", activo)
        self.assertIn("Escribe abajo", ninguno)

    def test_remembered_size_fits_the_window(self):
        t = self.r["tamano"]
        self.assertEqual(t[0], {"ancho": 1400, "alto": 900})   # cabe: igual
        self.assertEqual(t[1], {"ancho": 520, "alto": 420})    # minimo
        self.assertEqual(t[2], {"ancho": 1264, "alto": 784})   # tope: ventana - 16
        self.assertIsNone(t[3])                                # sin guardado
        self.assertIsNone(t[4])                                # guardado roto
        self.assertIsNone(t[5])                                # ventana angosta


class TestResizableDialog(unittest.TestCase):
    def test_css_allows_resizing_except_when_narrow(self):
        css = (WEB_DIR / "style.css").read_text(encoding="utf-8")
        bloque = css[css.index(".dialogo-ajustes {"):]
        bloque = bloque[:bloque.index("}")]
        self.assertIn("resize: both", bloque)
        self.assertIn("min-width", bloque)
        self.assertIn(".dialogo-ajustes { resize: none; }", css)


if __name__ == "__main__":
    unittest.main()
