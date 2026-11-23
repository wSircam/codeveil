"""Tests de los perfiles de chat (Android: Kotlin + XML; iOS: Swift).

El perfil se elige al crear el chat y no cambia: decide que extensiones
acepta un envio, que listas de la allowlist pueden activarse y como se
describe el envio en el mensaje de sistema. Nombres ficticios.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from codeveil.api import preview_turn_api
from codeveil.carpeta import Fragment, _build_allowlist, preview_turn
from codeveil.chats import BlockRecord, Chat, ChatError, ChatStore
from codeveil.lenguajes import perfiles
from codeveil.textproc import Options
from codeveil.views import chat_view
from test_server import ServidorBase  # noqa: E402

KOTLIN = Fragment("Pago.kt", "class Pago(val destination: String)")
SWIFT = Fragment("Pago.swift", "struct Pago { let destino: String }")
XML = Fragment(
    "activity_pago.xml",
    '<TextView xmlns:android="http://schemas.android.com/apk/res/android"\n'
    '    android:id="@+id/tv_pago" />',
)


def _chat(home, perfil=None):
    return ChatStore(home).create("t", "meta", "api", [], perfil)


class Registro(unittest.TestCase):
    def test_perfiles_incluidos(self):
        self.assertEqual([p.id for p in perfiles.todos()], ["android", "ios"])
        self.assertEqual(perfiles.defecto().id, "android")
        self.assertEqual(perfiles.ANDROID.extensiones(), [".kt", ".kts", ".java", ".gradle", ".groovy", ".xml"])
        self.assertEqual(perfiles.IOS.extensiones(), [".swift"])

    def test_para_config(self):
        self.assertEqual(perfiles.para_config(), [
            {"id": "android", "nombre": "Android (Kotlin, Java, Gradle + XML)",
             "extensiones": [".kt", ".kts", ".java", ".gradle", ".groovy", ".xml"]},
            {"id": "ios", "nombre": "iOS (Swift)", "extensiones": [".swift"]},
        ])

    def test_lenguaje_desconocido_no_se_registra(self):
        malo = perfiles.Profile("x", "X", ("cobol",), "COBOL", "cobol", "NEW_x")
        with self.assertRaises(ValueError):
            perfiles.registrar(malo)
        self.assertIsNone(perfiles.por_id_perfil("x"))

    def test_acepta(self):
        self.assertTrue(perfiles.ANDROID.acepta("A.kt"))
        self.assertTrue(perfiles.ANDROID.acepta("a.XML"))
        self.assertFalse(perfiles.ANDROID.acepta("A.swift"))
        self.assertTrue(perfiles.IOS.acepta("A.swift"))
        self.assertFalse(perfiles.IOS.acepta("A.kt"))
        # Sin extension es Kotlin (04 D.6): no es de iOS.
        self.assertFalse(perfiles.IOS.acepta("Archivo"))


class Modelo(unittest.TestCase):
    def test_por_defecto_android(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertEqual(_chat(home).perfil, "android")

    def test_crear_con_perfil(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertEqual(_chat(home, "ios").perfil, "ios")
            self.assertEqual(_chat(home, " IOS ").perfil, "ios")

    def test_perfil_invalido(self):
        with tempfile.TemporaryDirectory() as home:
            for malo in ("windows", "", "kotlin"):
                with self.assertRaises(ChatError) as error:
                    _chat(home, malo)
                self.assertEqual(str(error.exception), "perfil de chat invalido")

    def test_ida_y_vuelta_json(self):
        with tempfile.TemporaryDirectory() as home:
            store = ChatStore(home)
            chat = _chat(home, "ios")
            store.save(chat)
            leido = store.load(chat.id)
            self.assertEqual(leido.perfil, "ios")
            self.assertEqual(leido.to_json(), chat.to_json())
            self.assertEqual(store.list()[0]["perfil"], "ios")

    def test_chat_viejo_sin_campo_es_android(self):
        with tempfile.TemporaryDirectory() as home:
            datos = json.loads(_chat(home, "ios").to_json())
            del datos["perfil"]
            self.assertEqual(Chat.from_json(json.dumps(datos)).perfil, "android")

    def test_vista_incluye_perfil(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertEqual(chat_view(_chat(home, "ios"))["perfil"], "ios")


class Envio(unittest.TestCase):
    def test_api_rechaza_extension_fuera_del_perfil(self):
        with tempfile.TemporaryDirectory() as home:
            with self.assertRaises(ChatError) as error:
                preview_turn_api(_chat(home), "revisa", [KOTLIN, SWIFT])
            self.assertIn("este chat es Android (Kotlin, Java, Gradle + XML): .swift no esta permitido",
                          str(error.exception))
            with self.assertRaises(ChatError) as error:
                preview_turn_api(_chat(home, "ios"), "revisa", [KOTLIN])
            self.assertIn("este chat es iOS (Swift): .kt no esta permitido",
                          str(error.exception))

    def test_carpeta_rechaza_extension_fuera_del_perfil(self):
        with tempfile.TemporaryDirectory() as home:
            chat = ChatStore(home).create("t", "meta", "carpeta", [], "ios")
            with self.assertRaises(ChatError) as error:
                preview_turn(chat, "revisa", [XML], Options(), home)
            self.assertIn("este chat es iOS (Swift): .xml no esta permitido",
                          str(error.exception))

    def test_perfil_acepta_sus_lenguajes(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertTrue(preview_turn_api(_chat(home), "revisa", [KOTLIN, XML]).ok)
            self.assertTrue(preview_turn_api(_chat(home, "ios"), "revisa", [SWIFT]).ok)


class AllowlistPorPerfil(unittest.TestCase):
    """Solo cuentan las listas de los lenguajes del perfil presentes en el
    chat o en el envio (ver carpeta._build_allowlist)."""

    def _con_bloque_viejo(self, home, perfil, nombre):
        chat = _chat(home, perfil)
        chat.blocks.append(BlockRecord("b1", nombre, "", "File1", False, False, []))
        return chat

    def test_android_no_conserva_swift(self):
        with tempfile.TemporaryDirectory() as home:
            chat = self._con_bloque_viejo(home, "android", "Viejo.swift")
            allowlist = _build_allowlist(chat, Options(), [KOTLIN])
            self.assertEqual(allowlist.lenguajes, ("kotlin",))
            for nombre in ("guard", "struct", "UIViewController"):
                self.assertFalse(allowlist.keeps(nombre), nombre)
            self.assertTrue(allowlist.keeps("setContentView"))

    def test_ios_no_conserva_kotlin_ni_android(self):
        with tempfile.TemporaryDirectory() as home:
            chat = self._con_bloque_viejo(home, "ios", "Viejo.kt")
            allowlist = _build_allowlist(chat, Options(), [SWIFT])
            self.assertEqual(allowlist.lenguajes, ("swift",))
            for nombre in ("setContentView", "findViewById", "destination"):
                self.assertFalse(allowlist.keeps(nombre), nombre)
            self.assertTrue(allowlist.keeps("guard"))

    def test_solo_kotlin_no_activa_las_listas_de_xml(self):
        # Activar el perfil entero dejaria `destination` (atributo de XML)
        # sin ofuscar en el codigo Kotlin.
        with tempfile.TemporaryDirectory() as home:
            allowlist = _build_allowlist(_chat(home), Options(), [KOTLIN])
            self.assertEqual(allowlist.lenguajes, ("kotlin",))
            self.assertFalse(allowlist.keeps("destination"))
            previa = preview_turn_api(_chat(home), "revisa", [KOTLIN])
            self.assertNotIn("destination", previa.texto)

    def test_con_xml_activa_xml(self):
        with tempfile.TemporaryDirectory() as home:
            allowlist = _build_allowlist(_chat(home), Options(), [KOTLIN, XML])
            self.assertEqual(allowlist.lenguajes, ("kotlin", "xml"))


class Pagina(unittest.TestCase):
    """La pagina toma las extensiones del perfil del chat (perfiles.js)."""

    def _leer(self, nombre):
        from codeveil.server import WEB_DIR

        return (WEB_DIR / nombre).read_text(encoding="utf-8")

    def test_perfiles_js_servido_y_cargado(self):
        from codeveil.server import ESTATICOS

        self.assertIn("perfiles.js", ESTATICOS)
        self.assertIn('<script src="/static/perfiles.js"></script>', self._leer("index.html"))

    def test_extensiones_del_perfil_no_de_todos_los_lenguajes(self):
        self.assertNotIn("config.lenguajes", self._leer("snippets.js"))
        perfiles_js = self._leer("perfiles.js")
        self.assertIn("function extensionesSoportadas()", perfiles_js)
        self.assertIn("estado.chat.perfil", perfiles_js)
        self.assertNotIn("innerHTML", perfiles_js)

    def test_selector_del_borrador_y_encabezado(self):
        # Sin dialogo de crear: el perfil se elige en el chat en borrador.
        html = self._leer("index.html")
        for ident in ('id="borrador-perfil"', "el perfil queda fijo",
                      'id="chat-perfil"', 'id="aviso-perfil"'):
            self.assertIn(ident, html)
        self.assertNotIn('id="nuevo-perfil"', html)
        self.assertIn('$("borrador-perfil")', self._leer("perfiles.js"))
        self.assertIn("perfil: chat.perfil", self._leer("chats.js"))


class Servidor(ServidorBase):
    def test_config_expone_perfiles(self):
        codigo, _, cuerpo = self.get("/api/config")
        self.assertEqual(codigo, 200)
        datos = json.loads(cuerpo)
        self.assertEqual(datos["perfil_por_defecto"], "android")
        self.assertEqual([p["id"] for p in datos["perfiles"]], ["android", "ios"])
        self.assertEqual(datos["perfiles"][1]["extensiones"], [".swift"])

    def test_crear_con_perfil_y_editar_no_lo_cambia(self):
        codigo, _, cuerpo = self.post("/api/chats", {"title": "t", "goal": "g",
                                                     "mode": "api", "perfil": "ios"})
        self.assertEqual(codigo, 200)
        chat = json.loads(cuerpo)
        self.assertEqual(chat["perfil"], "ios")
        codigo, _, cuerpo = self.post("/api/chats/%s/editar" % chat["id"],
                                      {"title": "x", "goal": "y", "perfil": "android"})
        self.assertEqual(codigo, 200)
        self.assertEqual(json.loads(cuerpo)["perfil"], "ios")
        self.assertEqual(self.leer_chat(chat["id"])["perfil"], "ios")
        _, _, lista = self.get("/api/chats")
        self.assertEqual(json.loads(lista)[0]["perfil"], "ios")

    def test_crear_sin_perfil_es_android(self):
        self.assertEqual(self.crear_chat(mode="api")["perfil"], "android")

    def test_crear_con_perfil_invalido(self):
        codigo, _, cuerpo = self.post("/api/chats", {"title": "t", "mode": "api",
                                                     "perfil": "windows"})
        self.assertEqual(codigo, 400)
        self.assertIn("perfil de chat invalido", cuerpo.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
