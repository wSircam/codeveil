"""Side menu per chat: list view (navigation) or context of the open chat.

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


def list_view(html):
    return html[html.index('id="vista-lista"'):html.index("</nav>")]


def context_view(html):
    inicio = html.index('id="vista-contexto"')
    return html[inicio:html.index("</section>", inicio)]


# Minimal DOM in node: only what the view functions of panel.js touch.
NODE_SCRIPT = r"""
const fs = require("fs");
const vm = require("vm");
function nodo(id) {
  const clases = new Set();
  return {
    id, hidden: false, textContent: "", dataset: {}, open: false, offsetWidth: 0,
    classList: {
      add: (...c) => c.forEach((x) => clases.add(x)),
      remove: (...c) => c.forEach((x) => clases.delete(x)),
      contains: (c) => clases.has(c), toggle: () => {},
    },
    contains: () => false,
    focus() { ctx.enfocado = id; },
  };
}
const nodos = {};
const ctx = {
  enfocado: null,
  estado: { chat: null, vistaMenu: "lista" },
  $: (id) => (nodos[id] = nodos[id] || nodo(id)),
  esArchivado: (c) => !!c && c.status === "archivado",
  nombrePerfil: (p) => p,
  document: {
    body: nodo("body"),
    querySelector: () => null,
  },
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
const r = vm.runInContext(`(function () {
  var fotos = [];
  function foto(etiqueta) {
    fotos.push({ etiqueta: etiqueta, vista: estado.vistaMenu,
      lista: !$("vista-lista").hidden, contexto: !$("vista-contexto").hidden,
      titulo: $("contexto-titulo").textContent, archivado: !$("contexto-archivado").hidden,
      foco: enfocado });
  }
  var puras = [
    vistaMenuPara(null, "contexto"),
    vistaMenuPara({ id: "nuevo", borrador: true }, "contexto"),
    vistaMenuPara({ id: "a1" }, "contexto"),
    vistaMenuPara({ id: "a1" }, "lista"),
    vistaMenuPara({ id: "a1" }, undefined),
  ];
  mostrarVistaMenu("lista"); foto("inicio");
  estado.chat = { id: "nuevo", borrador: true, title: "Nuevo chat" };
  mostrarVistaMenu("contexto", { foco: true }); foto("borrador");
  estado.chat = { id: "a1", title: "Pagos", perfil: "android", status: "activo" };
  mostrarVistaMenu("contexto", { foco: true }); foto("entrar");
  mostrarVistaMenu("lista", { foco: true }); foto("volver");
  estado.chat = { id: "a2", title: "Viejo", perfil: "ios", status: "archivado" };
  enfocado = null;
  document.body.classList.add("menu-oculto");
  mostrarVistaMenu("contexto", { foco: true }); foto("angosto");
  return { puras: puras, fotos: fotos };
})()`, ctx);
console.log(JSON.stringify(r));
"""


class TestStructure(unittest.TestCase):
    def test_two_views_in_the_menu(self):
        html = read_web("index.html")
        menu = html[html.index('id="menu-lateral"'):html.index("</aside>")]
        self.assertIn('<nav id="vista-lista"', menu)
        self.assertRegex(menu, r'<section id="vista-contexto"[^>]*aria-labelledby="contexto-titulo"[^>]*hidden')
        self.assertLess(menu.index("vista-lista"), menu.index("vista-contexto"))

    def test_list_without_chat_sections(self):
        lista = list_view(read_web("index.html"))
        for ident in ("btn-nuevo-chat", "lista-chats", "seccion-archivados", "lista-archivados"):
            self.assertIn('id="%s"' % ident, lista)
        for ident in ("pedidos", "new-pendientes", "lista-bloques", "btn-volver-chats",
                      "contexto-titulo"):
            self.assertNotIn('id="%s"' % ident, lista)

    def test_context_without_list_or_tokens(self):
        contexto = context_view(read_web("index.html"))
        for ident in ("btn-volver-chats", "contexto-titulo", "contexto-perfil",
                      "contexto-archivado", "pedidos", "new-pendientes", "lista-bloques"):
            self.assertIn('id="%s"' % ident, contexto)
        for ident in ("btn-nuevo-chat", "lista-chats", "seccion-archivados", "btn-tokens",
                      "popover-tokens"):
            self.assertNotIn('id="%s"' % ident, contexto)
        # The back button comes first and is clear.
        self.assertLess(contexto.index('id="btn-volver-chats"'), contexto.index('id="contexto-titulo"'))
        self.assertIn("&larr; Chats</button>", contexto)
        self.assertIn('aria-label="Volver a la lista de chats"', contexto)
        # Context sections open by default.
        for ident in ("sec-preguntas", "sec-nuevos", "sec-fragmentos"):
            self.assertRegex(contexto, r'<details id="%s"[^>]*\bopen\b' % ident)

    def test_no_shortcut_to_switch_chat(self):
        html = read_web("index.html")
        menu = html[html.index('id="menu-lateral"'):html.index("</aside>")]
        self.assertNotIn("aria-keyshortcuts", menu)
        self.assertNotIn('type="search"', menu)


class TestWiring(unittest.TestCase):
    def test_click_on_the_list_enters_the_context(self):
        chats = read_web("chats.js")
        self.assertIn("entrarAChat(resumen.id)", function_body(chats, "itemChat"))
        entrar = function_body(read_web("panel.js"), "entrarAChat")
        self.assertIn('mostrarVistaMenu("contexto", { foco: true })', entrar)

    def test_painting_the_chat_keeps_the_view(self):
        cuerpo = function_body(read_web("chats.js"), "pintarChat")
        self.assertIn("mostrarVistaMenu(estado.vistaMenu)", cuerpo)

    def test_created_draft_moves_to_its_context_without_moving_focus(self):
        tras = function_body(read_web("preview.js"), "abrirTrasEnvio")
        self.assertIn('mostrarVistaMenu("contexto")', tras)
        self.assertNotIn("foco: true", tras)
        # Before using the title (which also rewrites the context one).
        self.assertLess(tras.index("mostrarVistaMenu"), tras.index("estrenarTitulo"))

    def test_automatic_title_reaches_the_context(self):
        titulo = read_web("titulo.js")
        self.assertIn('escribirTitulo($("contexto-titulo"), titulo)',
                      function_body(titulo, "mostrarTitulo"))
        self.assertIn('$("contexto-titulo")', function_body(titulo, "estrenarTitulo"))
        # pintarContexto does not overwrite the typewriter.
        self.assertIn("dataset.escribiendo", function_body(read_web("panel.js"), "pintarContexto"))

    def test_back_and_startup(self):
        panel = read_web("panel.js")
        iniciar = function_body(panel, "iniciarVistasMenu")
        self.assertIn('$("btn-volver-chats").addEventListener("click"', iniciar)
        self.assertIn('mostrarVistaMenu("lista", { foco: true })', iniciar)
        self.assertIn("iniciarVistasMenu()", read_web("app.js"))

    def test_storage_with_try(self):
        panel = read_web("panel.js")
        for nombre in ("leerPlegadas", "guardarPlegadas"):
            cuerpo = function_body(panel, nombre)
            self.assertIn("localStorage", cuerpo)
            self.assertLess(cuerpo.index("try {"), cuerpo.index("localStorage"))

    def test_animation_only_without_reduced_motion(self):
        css = read_web("style.css")
        movimiento = css[css.index("@media (prefers-reduced-motion: no-preference)"):]
        for texto in (".vista-entra-adelante", ".vista-entra-atras",
                      "@keyframes vista-adelante", "@keyframes vista-atras"):
            self.assertIn(texto, movimiento)
            self.assertNotIn(texto, css[:css.index("@media (prefers-reduced-motion: no-preference)")])

    def test_short_functions(self):
        panel = read_web("panel.js")
        for nombre in ("vistaMenuPara", "mostrarVistaMenu", "animarVista", "pintarContexto",
                       "enfocarItemAbierto", "entrarAChat", "iniciarVistasMenu"):
            self.assertLess(function_body(panel, nombre).count("\n"), 60, nombre)


class TestNodeViews(unittest.TestCase):
    @unittest.skipUnless(NODE, "node is not installed")
    def test_view_switch(self):
        salida = subprocess.run(
            [NODE, "-e", NODE_SCRIPT, os.path.join(str(WEB_DIR), "panel.js")],
            capture_output=True, check=True,
        ).stdout.decode("utf-8")
        datos = json.loads(salida)
        self.assertEqual(datos["puras"], ["lista", "lista", "contexto", "lista", "lista"])
        fotos = {foto.pop("etiqueta"): foto for foto in datos["fotos"]}
        self.assertEqual([fotos["inicio"][k] for k in ("vista", "lista", "contexto", "foco")],
                         ["lista", True, False, None])
        # The draft has no context: the list stays and focus does not move.
        self.assertEqual(fotos["borrador"]["vista"], "lista")
        self.assertIsNone(fotos["borrador"]["foco"])
        # Entering a chat: only the context, with its title and focus on "<- Chats".
        self.assertEqual(fotos["entrar"], {"vista": "contexto", "lista": False, "contexto": True,
                                           "titulo": "Pagos", "archivado": False,
                                           "foco": "btn-volver-chats"})
        # Back: only the list; without an item in the fake DOM focus falls on "Nuevo chat".
        self.assertEqual(fotos["volver"]["vista"], "lista")
        self.assertTrue(fotos["volver"]["lista"])
        self.assertFalse(fotos["volver"]["contexto"])
        self.assertEqual(fotos["volver"]["foco"], "btn-nuevo-chat")
        # Archived with the menu hidden (narrow): read-only context, no focus.
        self.assertEqual(fotos["angosto"]["vista"], "contexto")
        self.assertTrue(fotos["angosto"]["archivado"])
        self.assertIsNone(fotos["angosto"]["foco"])


if __name__ == "__main__":
    unittest.main()
