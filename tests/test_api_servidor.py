"""Recorrido del modo api a traves del servidor (item 5 de 08 F).

Servidor de la herramienta en un hilo (puerto 0) y proveedor falso
local; se comprueba que la vista previa coincide con lo enviado, que lo
servido esta restaurado, que la API key no aparece en ninguna salida y
que un chat api no escribe nada en workspace_root.
"""

from __future__ import annotations

import contextlib
import http.client
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import CODIGO, KEY, MENSAJE, NOMBRES_REALES, ProveedorFalso, config_para  # noqa: E402

from ofuscador.server import crear_servidor  # noqa: E402

ENTRADA = {
    "message": MENSAJE,
    "fragments": [{"filename": "MascotaRepositorio.kt", "label": "", "code": CODIGO, "mode": "auto"}],
    "proveedor": "falso",
    "modelo": "modelo-uno",
}


class BaseServidorApi(unittest.TestCase):
    """Servidor de la herramienta y proveedor falso en hilos."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = os.path.join(tmp.name, "home")
        self.workspace = os.path.join(tmp.name, "ia", "ofuscador")
        os.makedirs(self.home)
        with open(os.path.join(self.home, "api_key_falso.txt"), "w", encoding="utf-8") as handle:
            handle.write(KEY)
        self.falso = ProveedorFalso()
        self.addCleanup(self.falso.cerrar)
        config = config_para(self.falso)
        config["workspace_root"] = self.workspace
        self.salida = io.StringIO()
        with contextlib.redirect_stdout(self.salida), contextlib.redirect_stderr(self.salida):
            self.servidor = crear_servidor(self.home, config, puerto=0)
        # poll_interval corto: shutdown() espera un ciclo de sondeo (0.5 s por defecto).
        threading.Thread(
            target=self.servidor.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        ).start()
        # Las limpiezas corren en orden inverso: primero shutdown, luego close.
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)
        self.respuestas = ""

    def post(self, ruta, cuerpo, esperado=200):
        datos = json.dumps(cuerpo).encode("utf-8")
        conexion = http.client.HTTPConnection("127.0.0.1", self.servidor.server_address[1], timeout=20)
        try:
            with contextlib.redirect_stdout(self.salida), contextlib.redirect_stderr(self.salida):
                conexion.request("POST", ruta, body=datos, headers={
                    "X-Token": self.servidor.app.token,
                    "Content-Type": "application/json",
                    "Content-Length": str(len(datos)),
                })
                respuesta = conexion.getresponse()
                texto = respuesta.read().decode("utf-8")
        finally:
            conexion.close()
        self.respuestas += texto
        self.assertEqual(respuesta.status, esperado, texto)
        return json.loads(texto)

    def get(self, ruta):
        conexion = http.client.HTTPConnection("127.0.0.1", self.servidor.server_address[1], timeout=20)
        try:
            conexion.request("GET", ruta, headers={"X-Token": self.servidor.app.token})
            texto = conexion.getresponse().read().decode("utf-8")
        finally:
            conexion.close()
        self.respuestas += texto
        return json.loads(texto)


class TestRecorridoApi(BaseServidorApi):
    def test_recorrido(self):
        chat = self.post("/api/chats", {"title": "t", "goal": "mejorar buscarMascotas", "terms": []})
        self.assertEqual(chat["mode"], "api")
        ruta = "/api/chats/%s/" % chat["id"]
        previa = self.post(ruta + "previsualizar", ENTRADA)
        self.assertTrue(previa["ok"], previa)
        enviado = self.post(ruta + "enviar", ENTRADA)
        self.assertTrue(enviado["ok"], enviado)
        cuerpo = self.falso.recibidas[0]["body"]
        self.assertEqual(cuerpo["messages"][1:], previa["mensajes"])
        for nombre in NOMBRES_REALES:
            self.assertNotIn(nombre, self.falso.recibidas[0]["bruto"])

        vista = self.get("/api/chats/" + chat["id"])
        codigo = [s for s in vista["turns"][1]["segmentos"] if s["tipo"] == "codigo"][0]
        self.assertIn("buscarMascotas", codigo["code"])
        self.assertIn("NEW_edad", vista["new_pending"])
        self.assertIsNone(vista["workspace_path"])

        rehecho = self.post(ruta + "reconstruir", {"message": "", "fragments": []})
        self.assertTrue(rehecho["ok"], rehecho)
        self.assertEqual([m["role"] for m in self.falso.recibidas[1]["body"]["messages"]],
                         ["system", "user"])
        vista = self.get("/api/chats/" + chat["id"])
        self.assertTrue(vista["turns"][2]["rebuild"])

        configuracion = self.get("/api/config")
        self.assertNotIn("baseURL", json.dumps(configuracion))
        self.assertFalse(os.path.exists(self.workspace))
        self.assertNotIn(KEY, self.respuestas)
        self.assertNotIn(KEY, self.salida.getvalue())
        with open(os.path.join(self.home, "chats", chat["id"] + ".json"), encoding="utf-8") as h:
            self.assertNotIn(KEY, h.read())


class TestReconstruirForzado(BaseServidorApi):
    """Recrear contexto con fugas: se puede forzar con force, igual que
    enviar; una falla de ida y vuelta nunca (06, seccion 4)."""

    CON_FUGA = {"message": "mira https://ejemplo.com/x", "fragments": [],
                "proveedor": "falso", "modelo": "modelo-uno"}

    def chat_con_un_turno(self):
        chat = self.post("/api/chats", {"title": "t", "goal": "mejorar buscarMascotas", "terms": []})
        ruta = "/api/chats/%s/" % chat["id"]
        self.assertTrue(self.post(ruta + "enviar", ENTRADA)["ok"])
        return chat["id"], ruta

    def test_fugas_sin_y_con_force(self):
        chat_id, ruta = self.chat_con_un_turno()
        sin = self.post(ruta + "reconstruir", self.CON_FUGA)
        self.assertFalse(sin["ok"])
        self.assertTrue(sin["report"]["errors"])
        self.assertEqual(len(self.falso.recibidas), 1)
        self.assertEqual(len(self.get("/api/chats/" + chat_id)["turns"]), 2)

        forzado = self.post(ruta + "reconstruir", dict(self.CON_FUGA, force=True))
        self.assertTrue(forzado["ok"], forzado)
        self.assertEqual(len(self.falso.recibidas), 2)
        self.assertEqual([m["role"] for m in self.falso.recibidas[1]["body"]["messages"]],
                         ["system", "user"])
        vista = self.get("/api/chats/" + chat_id)
        self.assertTrue(vista["turns"][2]["rebuild"])
        self.assertNotIn(KEY, self.respuestas)

    def test_ida_y_vuelta_no_se_fuerza(self):
        _, ruta = self.chat_con_un_turno()
        with mock.patch("ofuscador.api.check_roundtrip", return_value="ida y vuelta fallida"):
            error = self.post(ruta + "reconstruir", dict(ENTRADA, force=True), esperado=400)
        self.assertIn("error", error)
        self.assertEqual(len(self.falso.recibidas), 1)


if __name__ == "__main__":
    unittest.main()
