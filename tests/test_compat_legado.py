"""Compatibilidad con los nombres antiguos (el proyecto se llamaba
"ofuscador"): variables de entorno, carpeta de datos, carpeta de trabajo
y marcador de chat. Todo con carpetas temporales y entorno parcheado:
nunca se toca el home real."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from codeveil import config
from codeveil.chats import LEGACY_MARKER_NAME, MARKER_NAME, ChatStore
from codeveil.proveedor import leer_api_key

KEY = "sk-test-1234567890"


class _HomeFalso(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("CODEVEIL_", "OFUSCADOR_"))}
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(Path, "home", return_value=self.home)
        patcher.start()
        self.addCleanup(patcher.stop)


class TestCarpetaDatos(_HomeFalso):
    def test_por_defecto_codeveil(self):
        self.assertEqual(config.default_home(), self.home / ".codeveil")

    def test_env_nuevo_gana_al_legado(self):
        os.environ["CODEVEIL_HOME"] = str(self.home / "a")
        os.environ["OFUSCADOR_HOME"] = str(self.home / "b")
        self.assertEqual(config.default_home(), self.home / "a")

    def test_env_legado(self):
        os.environ["OFUSCADOR_HOME"] = str(self.home / "b")
        self.assertEqual(config.default_home(), self.home / "b")

    def test_carpeta_legada_se_usa_en_su_sitio(self):
        (self.home / config.LEGACY_HOME_NAME).mkdir()
        self.assertEqual(config.default_home(), self.home / ".ofuscador")
        self.assertEqual(os.listdir(self.home), [".ofuscador"])

    def test_carpeta_nueva_gana_a_la_legada(self):
        (self.home / config.LEGACY_HOME_NAME).mkdir()
        (self.home / ".codeveil").mkdir()
        self.assertEqual(config.default_home(), self.home / ".codeveil")


class TestCarpetaTrabajo(_HomeFalso):
    def test_por_defecto(self):
        self.assertEqual(config.default_workspace_root(),
                         self.home / "CodeveilTrabajo")

    def test_legada_si_la_nueva_no_existe(self):
        (self.home / config.LEGACY_WORKSPACE_NAME).mkdir()
        self.assertEqual(config.default_workspace_root(),
                         self.home / "OfuscadorTrabajo")

    def test_nueva_gana(self):
        (self.home / config.LEGACY_WORKSPACE_NAME).mkdir()
        (self.home / "CodeveilTrabajo").mkdir()
        self.assertEqual(config.default_workspace_root(),
                         self.home / "CodeveilTrabajo")


class TestApiKeyEntorno(_HomeFalso):
    def test_variable_nueva(self):
        os.environ["CODEVEIL_API_KEY_FALSO"] = KEY
        self.assertEqual(leer_api_key(self.home, "falso"), KEY)

    def test_variable_legada(self):
        os.environ["OFUSCADOR_API_KEY_FALSO"] = KEY
        self.assertEqual(leer_api_key(self.home, "falso"), KEY)

    def test_nueva_gana(self):
        os.environ["CODEVEIL_API_KEY_FALSO"] = KEY
        os.environ["OFUSCADOR_API_KEY_FALSO"] = "sk-otra-0987654321"
        self.assertEqual(leer_api_key(self.home, "falso"), KEY)


class TestMarcadorLegado(_HomeFalso):
    def test_borrar_chat_con_marcador_legado(self):
        store = ChatStore(self.home / "datos")
        ws = self.home / "ws"
        ws.mkdir()
        (ws / LEGACY_MARKER_NAME).write_text("abc\n", encoding="utf-8")
        self.assertEqual(store._delete_workspace("abc", str(ws)), [])
        self.assertFalse(ws.exists())

    def test_marcador_nuevo(self):
        store = ChatStore(self.home / "datos")
        ws = self.home / "ws"
        ws.mkdir()
        (ws / MARKER_NAME).write_text("abc\n", encoding="utf-8")
        self.assertEqual(store._delete_workspace("abc", str(ws)), [])
        self.assertFalse(ws.exists())


if __name__ == "__main__":
    unittest.main()
