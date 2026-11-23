"""Revision por chat (guardada en el turno), linea de tiempo estilo chat y
dialogo unico "Editar" (06, secciones 4 y 5)."""

import json
import os
import unittest

from ofuscador.api import MAX_ITEMS_REVISION, _revision_guardada
from ofuscador.textproc import Report
from ofuscador.views import chat_view

from test_api import BaseApi

WEB = os.path.join(os.path.dirname(__file__), "..", "ofuscador", "web")


def leer_web(nombre):
    with open(os.path.join(WEB, nombre), encoding="utf-8") as handle:
        return handle.read()


class TestRevisionGuardada(BaseApi):
    def test_el_envio_guarda_la_revision_y_la_vista_la_expone(self):
        self.assertIsNone(chat_view(self.chat)["ultima_revision"])
        resultado = self.enviar(self.proveedor())
        self.assertTrue(resultado.ok, resultado.error)
        revision = chat_view(self.chat)["ultima_revision"]
        self.assertEqual(revision["strings_total"], resultado.report.strings_total)
        self.assertEqual(sorted(revision), sorted(
            ["kept", "strings_total", "strings_interpolated", "new_in_prompt",
             "plain_words_matching", "declared_but_kept", "errors", "warnings", "counts"]))
        guardado = json.loads(self.json_chat())["turns"][0]["meta"]["revision"]
        self.assertEqual(guardado, revision)
        self.enviar(self.proveedor(), "otra vez", [])
        self.assertEqual(chat_view(self.chat)["ultima_revision"]["strings_total"], 0)

    def test_listas_acotadas(self):
        reporte = Report()
        reporte.warnings = ["w%d" % n for n in range(MAX_ITEMS_REVISION + 50)]
        reporte.kept = {"x": ["k%d" % n for n in range(MAX_ITEMS_REVISION + 5)]}
        vista = _revision_guardada(reporte)
        self.assertEqual(len(vista["warnings"]), MAX_ITEMS_REVISION)
        self.assertEqual(len(vista["kept"]["x"]), MAX_ITEMS_REVISION)


class TestPaginaChat(unittest.TestCase):
    def test_un_solo_editar(self):
        chats = leer_web("chats.js")
        self.assertIn('texto: "Editar"', chats)
        self.assertNotIn("Renombrar", chats)
        self.assertNotIn("Editar objetivo", chats)

    def test_revision_por_chat(self):
        panel, preview, core = leer_web("panel.js"), leer_web("preview.js"), leer_web("core.js")
        self.assertNotIn("estado.revision,", panel)
        self.assertNotIn("estado.revision =", preview)
        self.assertIn("revisiones", core)
        self.assertIn("ultima_revision", panel)

    def test_linea_estilo_chat(self):
        linea, css = leer_web("linea.js"), leer_web("style.css")
        self.assertNotIn("Mensaje del humano", linea)
        self.assertIn("contexto recreado", linea)
        self.assertIn(".burbuja", css)
        self.assertGreaterEqual(css.count("--burbuja-fondo:"), 2)


if __name__ == "__main__":
    unittest.main()
