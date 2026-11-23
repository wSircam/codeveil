"""Menu lateral por chat: vista de lista (navegacion) o contexto del chat abierto."""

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


def vista_lista(html):
    return html[html.index('id="vista-lista"'):html.index("</nav>")]


def vista_contexto(html):
    inicio = html.index('id="vista-contexto"')
    return html[inicio:html.index("</section>", inicio)]


# DOM minimo en node: solo lo que tocan las funciones de vistas de panel.js.
SCRIPT_NODE = r"""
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


class TestEstructura(unittest.TestCase):
    def test_dos_vistas_en_el_menu(self):
        html = leer_web("index.html")
        menu = html[html.index('id="menu-lateral"'):html.index("</aside>")]
        self.assertIn('<nav id="vista-lista"', menu)
        self.assertRegex(menu, r'<section id="vista-contexto"[^>]*aria-labelledby="contexto-titulo"[^>]*hidden')
        self.assertLess(menu.index("vista-lista"), menu.index("vista-contexto"))

    def test_lista_sin_secciones_del_chat(self):
        lista = vista_lista(leer_web("index.html"))
        for ident in ("btn-nuevo-chat", "lista-chats", "seccion-archivados", "lista-archivados"):
            self.assertIn('id="%s"' % ident, lista)
        for ident in ("pedidos", "new-pendientes", "lista-bloques", "btn-volver-chats",
                      "contexto-titulo"):
            self.assertNotIn('id="%s"' % ident, lista)

    def test_contexto_sin_lista_ni_tokens(self):
        contexto = vista_contexto(leer_web("index.html"))
        for ident in ("btn-volver-chats", "contexto-titulo", "contexto-perfil",
                      "contexto-archivado", "pedidos", "new-pendientes", "lista-bloques"):
            self.assertIn('id="%s"' % ident, contexto)
        for ident in ("btn-nuevo-chat", "lista-chats", "seccion-archivados", "btn-tokens",
                      "popover-tokens"):
            self.assertNotIn('id="%s"' % ident, contexto)
        # El boton de volver va primero y es claro.
        self.assertLess(contexto.index('id="btn-volver-chats"'), contexto.index('id="contexto-titulo"'))
        self.assertIn("&larr; Chats</button>", contexto)
        self.assertIn('aria-label="Volver a la lista de chats"', contexto)
        # Secciones del contexto abiertas por defecto.
        for ident in ("sec-preguntas", "sec-nuevos", "sec-fragmentos"):
            self.assertRegex(contexto, r'<details id="%s"[^>]*\bopen\b' % ident)

    def test_sin_atajo_para_cambiar_de_chat(self):
        html = leer_web("index.html")
        menu = html[html.index('id="menu-lateral"'):html.index("</aside>")]
        self.assertNotIn("aria-keyshortcuts", menu)
        self.assertNotIn('type="search"', menu)


class TestCableado(unittest.TestCase):
    def test_clic_en_la_lista_entra_al_contexto(self):
        chats = leer_web("chats.js")
        self.assertIn("entrarAChat(resumen.id)", cuerpo_funcion(chats, "itemChat"))
        entrar = cuerpo_funcion(leer_web("panel.js"), "entrarAChat")
        self.assertIn('mostrarVistaMenu("contexto", { foco: true })', entrar)

    def test_pintar_chat_conserva_la_vista(self):
        cuerpo = cuerpo_funcion(leer_web("chats.js"), "pintarChat")
        self.assertIn("mostrarVistaMenu(estado.vistaMenu)", cuerpo)

    def test_borrador_creado_pasa_a_su_contexto_sin_mover_el_foco(self):
        tras = cuerpo_funcion(leer_web("preview.js"), "abrirTrasEnvio")
        self.assertIn('mostrarVistaMenu("contexto")', tras)
        self.assertNotIn("foco: true", tras)
        # Antes de estrenar el titulo (que reescribe tambien el del contexto).
        self.assertLess(tras.index("mostrarVistaMenu"), tras.index("estrenarTitulo"))

    def test_titulo_automatico_llega_al_contexto(self):
        titulo = leer_web("titulo.js")
        self.assertIn('escribirTitulo($("contexto-titulo"), titulo)',
                      cuerpo_funcion(titulo, "mostrarTitulo"))
        self.assertIn('$("contexto-titulo")', cuerpo_funcion(titulo, "estrenarTitulo"))
        # pintarContexto no pisa la maquina de escribir.
        self.assertIn("dataset.escribiendo", cuerpo_funcion(leer_web("panel.js"), "pintarContexto"))

    def test_volver_y_arranque(self):
        panel = leer_web("panel.js")
        iniciar = cuerpo_funcion(panel, "iniciarVistasMenu")
        self.assertIn('$("btn-volver-chats").addEventListener("click"', iniciar)
        self.assertIn('mostrarVistaMenu("lista", { foco: true })', iniciar)
        self.assertIn("iniciarVistasMenu()", leer_web("app.js"))

    def test_almacenamiento_con_try(self):
        panel = leer_web("panel.js")
        for nombre in ("leerPlegadas", "guardarPlegadas"):
            cuerpo = cuerpo_funcion(panel, nombre)
            self.assertIn("localStorage", cuerpo)
            self.assertLess(cuerpo.index("try {"), cuerpo.index("localStorage"))

    def test_animacion_solo_sin_movimiento_reducido(self):
        css = leer_web("style.css")
        movimiento = css[css.index("@media (prefers-reduced-motion: no-preference)"):]
        for texto in (".vista-entra-adelante", ".vista-entra-atras",
                      "@keyframes vista-adelante", "@keyframes vista-atras"):
            self.assertIn(texto, movimiento)
            self.assertNotIn(texto, css[:css.index("@media (prefers-reduced-motion: no-preference)")])

    def test_funciones_cortas(self):
        panel = leer_web("panel.js")
        for nombre in ("vistaMenuPara", "mostrarVistaMenu", "animarVista", "pintarContexto",
                       "enfocarItemAbierto", "entrarAChat", "iniciarVistasMenu"):
            self.assertLess(cuerpo_funcion(panel, nombre).count("\n"), 60, nombre)


class TestVistasNode(unittest.TestCase):
    @unittest.skipUnless(NODE, "node no esta instalado")
    def test_cambio_de_vista(self):
        salida = subprocess.run(
            [NODE, "-e", SCRIPT_NODE, os.path.join(str(WEB_DIR), "panel.js")],
            capture_output=True, check=True,
        ).stdout.decode("utf-8")
        datos = json.loads(salida)
        self.assertEqual(datos["puras"], ["lista", "lista", "contexto", "lista", "lista"])
        fotos = {foto.pop("etiqueta"): foto for foto in datos["fotos"]}
        self.assertEqual([fotos["inicio"][k] for k in ("vista", "lista", "contexto", "foco")],
                         ["lista", True, False, None])
        # El borrador no tiene contexto: sigue la lista y el foco no se mueve.
        self.assertEqual(fotos["borrador"]["vista"], "lista")
        self.assertIsNone(fotos["borrador"]["foco"])
        # Entrar a un chat: solo el contexto, con su titulo y foco en "<- Chats".
        self.assertEqual(fotos["entrar"], {"vista": "contexto", "lista": False, "contexto": True,
                                           "titulo": "Pagos", "archivado": False,
                                           "foco": "btn-volver-chats"})
        # Volver: solo la lista; sin item en el DOM falso el foco cae en "Nuevo chat".
        self.assertEqual(fotos["volver"]["vista"], "lista")
        self.assertTrue(fotos["volver"]["lista"])
        self.assertFalse(fotos["volver"]["contexto"])
        self.assertEqual(fotos["volver"]["foco"], "btn-nuevo-chat")
        # Archivado con el menu oculto (angosto): contexto en solo lectura, sin foco.
        self.assertEqual(fotos["angosto"]["vista"], "contexto")
        self.assertTrue(fotos["angosto"]["archivado"])
        self.assertIsNone(fotos["angosto"]["foco"])


if __name__ == "__main__":
    unittest.main()
