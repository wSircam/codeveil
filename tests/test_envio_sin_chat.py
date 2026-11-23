"""Escribir y enviar sin elegir un chat: la pagina abre un chat nuevo en
borrador (sin dialogo de crear) y Revisar/Enviar trabajan sobre el.

Antes, con la pagina recien abierta (sin chat elegido), "Enviar" no hacia
nada y "Revisar" fallaba; despues se creaba un chat al vuelo. Ahora el
borrador no existe en disco hasta el primer envio (test_chat_borrador.py).
"""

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


class TestEstatico(unittest.TestCase):
    def test_revisar_y_enviar_aseguran_un_chat(self):
        js = leer_web("preview.js")
        for nombre in ("revisar", "enviarDirecto"):
            cuerpo = cuerpo_funcion(js, nombre)
            self.assertIn("hayAlgoQueEnviar()", cuerpo, nombre)
            self.assertIn("await asegurarChat()", cuerpo, nombre)
            # Ya no hay un return silencioso cuando falta el chat.
            self.assertNotIn("if (!estado.chat", cuerpo, nombre)

    def test_botones_activos_sin_chat(self):
        cuerpo = cuerpo_funcion(leer_web("chats.js"), "actualizarBotones")
        self.assertIn("(!chat || !esArchivado(chat))", cuerpo)

    def test_sin_dialogo_de_crear(self):
        html = leer_web("index.html")
        for ident in ('id="form-nuevo"', 'id="nuevo-titulo"', 'id="nuevo-terminos"',
                      'id="btn-crear"'):
            self.assertNotIn(ident, html)
        app = leer_web("app.js")
        self.assertNotIn("form-nuevo", app)
        nuevo = app[app.index('$("btn-nuevo-chat").addEventListener'):]
        self.assertIn("abrirBorrador()", nuevo[:nuevo.index("});")])

    def test_la_pagina_abre_un_borrador(self):
        app = leer_web("app.js")
        arranque = app[app.index("cargarConfig().then"):]
        self.assertIn("abrirBorrador()", arranque[:arranque.index("});")])
        # Borrar el chat abierto deja un borrador, no una pagina vacia.
        self.assertIn("abrirBorrador()", cuerpo_funcion(leer_web("chats.js"), "confirmarBorrarChat"))

    def test_asegurar_chat_no_crea_nada(self):
        cuerpo = cuerpo_funcion(leer_web("chats.js"), "asegurarChat")
        self.assertNotIn('api("POST"', cuerpo)

    def test_envio_del_borrador_manda_perfil_y_abre_el_chat_creado(self):
        js = leer_web("preview.js")
        self.assertIn("datosBorrador(estado.chat)", cuerpo_funcion(js, "revisar"))
        self.assertIn("datosBorrador(chatEnvio)", cuerpo_funcion(js, "enviar"))
        tras = cuerpo_funcion(js, "abrirTrasEnvio")
        self.assertIn("datos.chat_id", tras)
        self.assertIn("seguirTitulo(id)", tras)


SCRIPT_NODE = r"""
const fs = require("fs");
const vm = require("vm");
const ctx = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
const r = vm.runInContext(`JSON.stringify([
  chatBorrador({perfil_por_defecto: "android", terminos_txt: ["Acme", "Banco"]}),
  chatBorrador({perfil_por_defecto: "ios"}),
  chatBorrador(null),
  datosBorrador(chatBorrador({perfil_por_defecto: "ios", terminos_txt: ["Acme"]})),
  datosBorrador({id: "20261122-101010-abcd", perfil: "android", terms: ["x"]}),
  datosBorrador(null)
])`, ctx);
process.stdout.write(r);
"""


@unittest.skipUnless(NODE, "node no esta instalado")
class TestChatBorrador(unittest.TestCase):
    def test_borrador_perfil_por_defecto_y_terminos(self):
        salida = subprocess.run(
            [NODE, "-e", SCRIPT_NODE, os.path.join(str(WEB_DIR), "chats.js")],
            capture_output=True, text=True, timeout=30, check=True,
        )
        android, ios, vacio, datos, creado, nada = json.loads(salida.stdout)
        self.assertEqual(android["id"], "nuevo")
        self.assertTrue(android["borrador"])
        self.assertEqual(android["title"], "Nuevo chat")
        self.assertEqual((android["perfil"], android["terms"]), ("android", ["Acme", "Banco"]))
        self.assertEqual((android["turns"], android["blocks"], android["status"]),
                         ([], [], "activo"))
        self.assertEqual(ios["perfil"], "ios")
        self.assertEqual(ios["terms"], [])
        self.assertEqual(vacio["perfil"], "android")
        self.assertEqual(datos, {"perfil": "ios", "terms": ["Acme"]})
        self.assertEqual(creado, {})
        self.assertEqual(nada, {})


if __name__ == "__main__":
    unittest.main()
