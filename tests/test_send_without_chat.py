"""Writing and sending without choosing a chat: the page opens a new draft
chat (no create dialog) and Review/Send work on it.

These tests read the web files, which keep their old names and Spanish
texts until the frontend migration. The draft does not exist on disk
until the first send (test_chat_draft.py).
"""

import json
import os
import re
import shutil
import subprocess
import unittest

from codeveil.server import WEB_DIR

NODE = shutil.which("node")


def read_web(name):
    with open(os.path.join(str(WEB_DIR), name), encoding="utf-8") as handle:
        return handle.read()


def function_body(js, name):
    start = re.search(r"(async )?function %s\(" % name, js).start()
    end = js.index("\n}\n", start)
    return js[start:end]


class TestStatic(unittest.TestCase):
    def test_review_and_send_ensure_a_chat(self):
        js = read_web("preview.js")
        for name in ("revisar", "enviarDirecto"):
            body = function_body(js, name)
            self.assertIn("hayAlgoQueEnviar()", body, name)
            self.assertIn("await asegurarChat()", body, name)
            # There is no silent return anymore when the chat is missing.
            self.assertNotIn("if (!estado.chat", body, name)

    def test_buttons_active_without_a_chat(self):
        body = function_body(read_web("chats.js"), "actualizarBotones")
        self.assertIn("(!chat || !esArchivado(chat))", body)

    def test_no_create_dialog(self):
        html = read_web("index.html")
        for ident in ('id="form-nuevo"', 'id="nuevo-titulo"', 'id="nuevo-terminos"',
                      'id="btn-crear"'):
            self.assertNotIn(ident, html)
        app = read_web("app.js")
        self.assertNotIn("form-nuevo", app)
        new_part = app[app.index('$("btn-nuevo-chat").addEventListener'):]
        self.assertIn("abrirBorrador()", new_part[:new_part.index("});")])

    def test_the_page_opens_a_draft(self):
        app = read_web("app.js")
        startup = app[app.index("cargarConfig().then"):]
        self.assertIn("abrirBorrador()", startup[:startup.index("});")])
        # Deleting the open chat leaves a draft, not an empty page.
        self.assertIn("abrirBorrador()", function_body(read_web("chats.js"), "confirmarBorrarChat"))

    def test_ensure_chat_creates_nothing(self):
        body = function_body(read_web("chats.js"), "asegurarChat")
        self.assertNotIn('api("POST"', body)

    def test_draft_send_sends_the_profile_and_opens_the_created_chat(self):
        js = read_web("preview.js")
        self.assertIn("datosBorrador(estado.chat)", function_body(js, "revisar"))
        self.assertIn("datosBorrador(chatEnvio)", function_body(js, "enviar"))
        after = function_body(js, "abrirTrasEnvio")
        self.assertIn("datos.chat_id", after)
        self.assertIn("seguirTitulo(id)", after)


NODE_SCRIPT = r"""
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


@unittest.skipUnless(NODE, "node is not installed")
class TestChatDraft(unittest.TestCase):
    def test_draft_default_profile_and_terms(self):
        output = subprocess.run(
            [NODE, "-e", NODE_SCRIPT, os.path.join(str(WEB_DIR), "chats.js")],
            capture_output=True, text=True, timeout=30, check=True,
        )
        android, ios, vacio, datos, creado, nada = json.loads(output.stdout)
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
