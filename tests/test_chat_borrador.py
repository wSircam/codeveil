"""Chat nuevo en borrador: no existe en disco hasta el primer envio.

La pagina abre un chat en borrador (id "nuevo"); Revisar usa
POST /api/chats/nuevo/previsualizar y Enviar POST /api/chats/nuevo/enviar.
El servidor arma el chat en memoria con el perfil y los terminos del
cuerpo y lo guarda solo si el envio sale bien.
"""

from __future__ import annotations

import http.client
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import CODIGO, NOMBRES_REALES  # noqa: E402
from test_api_servidor import ENTRADA, BaseServidorApi  # noqa: E402

SWIFT = {"filename": "Tienda.swift", "label": "", "code": "struct Tienda { let nombre: String }",
         "mode": "auto"}


class TestBorrador(BaseServidorApi):
    def chats_en_disco(self):
        carpeta = os.path.join(self.home, "chats")
        return sorted(os.listdir(carpeta)) if os.path.isdir(carpeta) else []

    def test_revisar_no_crea_nada(self):
        datos = self.post("/api/chats/nuevo/previsualizar", dict(ENTRADA, terms=["Acme"]))
        self.assertTrue(datos["ok"], datos)
        self.assertIn("Archivo: Cls1.kt", datos["markdown"])
        for nombre in NOMBRES_REALES:
            self.assertNotIn(nombre, datos["markdown"])
        self.assertEqual(self.chats_en_disco(), [])
        self.assertEqual(self.get("/api/chats"), [])
        self.assertEqual(self.falso.recibidas, [])

    def test_enviar_crea_el_chat_con_su_perfil(self):
        datos = self.post("/api/chats/nuevo/enviar", dict(ENTRADA, perfil="android"))
        self.assertTrue(datos["ok"], datos)
        chat_id = datos["chat_id"]
        self.assertEqual(self.chats_en_disco(), [chat_id + ".json"])
        chat = self.get("/api/chats/" + chat_id)
        self.assertEqual((chat["perfil"], chat["mode"], chat["status"]), ("android", "api", "activo"))
        self.assertEqual([t["role"] for t in chat["turns"]], ["mensaje", "respuesta"])
        self.assertEqual(chat["goal"], "")
        # Un segundo envio va al chat creado, no a otro borrador.
        self.post("/api/chats/%s/enviar" % chat_id, dict(ENTRADA))
        self.assertEqual(len(self.chats_en_disco()), 1)

    def test_perfil_ios_y_extension_fuera_del_perfil(self):
        mal = self.post("/api/chats/nuevo/enviar", dict(ENTRADA, perfil="ios"), esperado=400)
        self.assertIn("this chat is iOS (Swift)", mal["error"])
        self.assertEqual(self.chats_en_disco(), [])
        datos = self.post("/api/chats/nuevo/enviar", dict(
            ENTRADA, perfil="ios", message="revisa Tienda", fragments=[SWIFT]))
        self.assertTrue(datos["ok"], datos)
        self.assertEqual(self.get("/api/chats/" + datos["chat_id"])["perfil"], "ios")

    def test_perfil_desconocido_no_crea_nada(self):
        datos = self.post("/api/chats/nuevo/enviar", dict(ENTRADA, perfil="cobol"), esperado=400)
        self.assertIn("perfil", datos["error"])
        self.assertEqual(self.chats_en_disco(), [])

    def test_envio_fallido_no_crea_nada(self):
        self.falso.modo = "500"
        datos = self.post("/api/chats/nuevo/enviar", dict(ENTRADA))
        self.assertFalse(datos["ok"])
        self.assertIsNone(datos["chat_id"])
        self.assertEqual(self.chats_en_disco(), [])

    def test_fugas_sin_force_no_crea_nada(self):
        datos = self.post("/api/chats/nuevo/enviar", dict(
            ENTRADA, message="usa el servidor 192.168.10.20"))
        self.assertFalse(datos["ok"])
        self.assertTrue(datos["report"]["errors"])
        self.assertEqual(self.chats_en_disco(), [])
        self.assertEqual(self.falso.recibidas, [])

    def test_vacio_no_crea_nada(self):
        datos = self.post("/api/chats/nuevo/enviar", {"message": "", "fragments": []},
                          esperado=400)
        self.assertIn("envio vacio", datos["error"])
        self.assertEqual(self.chats_en_disco(), [])

    def test_terminos_del_borrador(self):
        datos = self.post("/api/chats/nuevo/enviar", dict(
            ENTRADA, message="pedido de Acme", terms=["Acme"]))
        self.assertTrue(datos["ok"], datos)
        self.assertNotIn("Acme", self.falso.recibidas[0]["bruto"])
        self.assertEqual(self.get("/api/chats/" + datos["chat_id"])["terms"], ["Acme"])

    def sin_token(self, metodo, ruta):
        conexion = http.client.HTTPConnection("127.0.0.1", self.servidor.server_address[1], timeout=20)
        try:
            cuerpo = json.dumps(ENTRADA).encode("utf-8") if metodo == "POST" else None
            conexion.request(metodo, ruta, body=cuerpo, headers={"Content-Type": "application/json"})
            return conexion.getresponse().status
        finally:
            conexion.close()

    def test_control_de_acceso(self):
        chat = self.post("/api/chats", {"mode": "api"})
        for metodo, ruta in (("POST", "/api/chats/nuevo/enviar"),
                             ("POST", "/api/chats/nuevo/previsualizar"),
                             ("GET", "/api/chats/%s/titulo" % chat["id"])):
            self.assertEqual(self.sin_token(metodo, ruta), 403, ruta)
        self.assertEqual(self.falso.recibidas, [])

    def test_otras_acciones_del_borrador_no_existen(self):
        for accion in ("editar", "reconstruir", "archivar"):
            self.post("/api/chats/nuevo/" + accion, {}, esperado=400)
        self.assertEqual(self.chats_en_disco(), [])

    def test_codigo_no_sale_sin_ofuscar(self):
        self.post("/api/chats/nuevo/enviar", dict(ENTRADA))
        for recibida in self.falso.recibidas:
            for nombre in NOMBRES_REALES:
                self.assertNotIn(nombre, recibida["bruto"])
            self.assertNotIn(CODIGO.split("\n")[0], recibida["bruto"])


if __name__ == "__main__":
    unittest.main()
