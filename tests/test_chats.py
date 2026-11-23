"""Tests de chats (08 H, items 1, 2, 14, 18 y 20): ida y vuelta por
JSON, ChatStore, check_paths, borrado con marcador y escritura atomica.

Se usan directorios temporales para OFUSCADOR_HOME y workspace_root.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from ofuscador.chats import (
    MARKER_NAME,
    Chat,
    ChatError,
    ChatStore,
    atomic_write_text,
    check_paths,
)
from ofuscador.mapping import Mapping


def build_chat() -> Chat:
    """Chat de prueba con mapa, bloque y turno completos."""
    mapping = Mapping()
    mapping.ensure_symbol("LibroRepository", "Cls")
    mapping.ensure_symbol("api", "prop")
    mapping.ensure_string('"hola buscando $titulo"')
    mapping.ensure_term("tienda")
    mapping.ensure_file("LibroRepository.kt", "Cls1.kt")
    chat = Chat(
        id="20261120-120000-abcd",
        title="buscar por idioma",
        goal="agregar parametro idioma",
        mode="carpeta",
        status="activo",
        terms=["Marca Registrada"],
        mapping=mapping,
    )
    from ofuscador.chats import BlockRecord, Turn

    record = BlockRecord(
        block_id="b1",
        filename_real="LibroRepository.kt",
        label="",
        file_alias="Cls1.kt",
    )
    record.add_version("humano", "class Cls1 {\n    fun fn1() {}\n}", 1)
    chat.blocks.append(record)
    chat.turns.append(
        Turn(n=1, role="mensaje", text="mensaje real", at="2026-11-20T12:00:00", meta={})
    )
    chat.pending_requests = ["- Necesito Cls3"]
    chat.resolved_new = ["NEW_viejo"]
    chat.control_hashes = {"PROMPT.md": "abc"}
    chat.workspace_path = "/tmp/no-existe"
    chat.unexpected = ["x.txt"]
    return chat


class TestIdaYVuelta(unittest.TestCase):
    """08 H.1: Chat hace ida y vuelta por JSON sin perdida."""

    def test_roundtrip_completo(self):
        chat = build_chat()
        data = chat.to_json()
        copy = Chat.from_json(data)
        self.assertEqual(json.loads(copy.to_json()), json.loads(data))

    def test_mapa_anidado_se_conserva(self):
        chat = build_chat()
        copy = Chat.from_json(chat.to_json())
        self.assertEqual(copy.mapping.to_json(), chat.mapping.to_json())
        self.assertEqual(copy.mapping.alias_of("LibroRepository"), "Cls1")
        self.assertEqual(copy.mapping.ensure_string('"nuevo"'), "STR_2")

    def test_roundtrip_archivado(self):
        chat = build_chat()
        chat.archive("2026-11-01T10:00:00")
        copy = Chat.from_json(chat.to_json())
        self.assertEqual(copy.status, "archivado")
        self.assertEqual(copy.archived_at, "2026-11-01T10:00:00")
        self.assertEqual(json.loads(copy.to_json()), json.loads(chat.to_json()))

    def test_json_roto_da_chat_error(self):
        with self.assertRaises(ChatError):
            Chat.from_json("{no es json")


class ChatTestBase(unittest.TestCase):
    """Directorios temporales para home y workspace."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = os.path.join(self._tmp.name, "home")
        self.workspace = os.path.join(self._tmp.name, "trabajo")
        os.makedirs(self.home)
        self.store = ChatStore(self.home)


class TestChatStore(ChatTestBase):
    """08 H.1: crear, guardar, cargar, listar y purgar."""

    def test_crear_guardar_cargar(self):
        chat = self.store.create("titulo", "objetivo", "carpeta", ["termino"])
        chat.goal = "objetivo"
        self.store.save(chat)
        loaded = self.store.load(chat.id)
        self.assertEqual(loaded.title, "titulo")
        self.assertEqual(loaded.goal, "objetivo")
        self.assertEqual(loaded.terms, ["termino"])
        self.assertEqual(json.loads(loaded.mapping.to_json())["version"], 1)

    def test_guardar_en_chats_de_home(self):
        chat = self.store.create("t", "g", "carpeta", [])
        self.store.save(chat)
        expected = os.path.join(self.home, "chats", chat.id + ".json")
        self.assertTrue(os.path.isfile(expected))

    def test_listar_sin_codigo(self):
        chat = self.store.create("titulo x", "objetivo secreto", "carpeta", [])
        chat.goal = "objetivo real privado"
        self.store.save(chat)
        items = self.store.list()
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(
            sorted(item.keys()),
            [
                "archived_at",
                "id",
                "mode",
                "n_blocks",
                "n_turns",
                "perfil",
                "status",
                "title",
                "title_auto",
                "updated",
            ],
        )
        self.assertNotIn("objetivo", json.dumps(item))

    def test_id_invalido_rechazado(self):
        for bad in ("", "no-es-id", "../../etc", "20261120-120000-ZZZZ"):
            with self.assertRaises(ChatError):
                self.store.load(bad)

    def test_cargar_inexistente(self):
        with self.assertRaises(ChatError):
            self.store.load("20261120-120000-abcd")

    def test_modo_invalido(self):
        with self.assertRaises(ChatError):
            self.store.create("t", "g", "otro", [])


class TestDelete(ChatTestBase):
    """08 H.14: borrar chat y carpeta de trabajo."""

    def test_borra_json_y_carpeta_con_marcador(self):
        chat = self.store.create("t", "g", "carpeta", [])
        chat.workspace_path = os.path.join(self.workspace, chat.id)
        os.makedirs(chat.workspace_path)
        with open(os.path.join(chat.workspace_path, MARKER_NAME), "w") as handle:
            handle.write(chat.id)
        self.store.save(chat)
        warnings = self.store.delete(chat.id)
        self.assertEqual(warnings, [])
        self.assertFalse(os.path.exists(chat.workspace_path))
        self.assertFalse(
            os.path.exists(os.path.join(self.home, "chats", chat.id + ".json"))
        )

    def test_sin_marcador_no_borra_la_carpeta(self):
        chat = self.store.create("t", "g", "carpeta", [])
        chat.workspace_path = os.path.join(self.workspace, chat.id)
        os.makedirs(chat.workspace_path)
        self.store.save(chat)
        warnings = self.store.delete(chat.id)
        self.assertTrue(os.path.isdir(chat.workspace_path))
        self.assertTrue(warnings)


class TestCheckPaths(unittest.TestCase):
    """08 H.2 y 18: check_paths rechaza y avisa."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = self._tmp.name

    def test_workspace_dentro_de_home(self):
        home = os.path.join(self.base, "homecfg")
        ws = os.path.join(home, "ws")
        os.makedirs(ws)
        with self.assertRaises(ChatError):
            check_paths(home, ws)

    def test_home_dentro_de_workspace(self):
        ws = os.path.join(self.base, "raiz")
        home = os.path.join(ws, "homecfg")
        os.makedirs(home)
        with self.assertRaises(ChatError):
            check_paths(home, ws)

    def test_iguales(self):
        path = os.path.join(self.base, "igual")
        os.makedirs(path)
        with self.assertRaises(ChatError):
            check_paths(path, path)

    def test_directorio_personal(self):
        import pathlib

        with self.assertRaises(ChatError):
            check_paths(self.base, str(pathlib.Path.home()))

    def test_dentro_de_repo_git(self):
        repo = os.path.join(self.base, "repo")
        os.makedirs(os.path.join(repo, ".git"))
        ws = os.path.join(repo, "ws")
        home = os.path.join(repo, "home")
        os.makedirs(ws)
        os.makedirs(home)
        with self.assertRaises(ChatError):
            check_paths(home, ws)

    def test_home_dentro_de_ia_root(self):
        ia_root = os.path.join(self.base, "ia")
        home = os.path.join(ia_root, "homecfg")
        ws = os.path.join(self.base, "trabajo")
        os.makedirs(home)
        os.makedirs(ws)
        with self.assertRaises(ChatError):
            check_paths(home, ws, ai_root=ia_root)

    def test_aviso_workspace_fuera_de_ia_root(self):
        home = os.path.join(self.base, "homecfg")
        ws = os.path.join(self.base, "afuera")
        ia_root = os.path.join(self.base, "ia")
        os.makedirs(home)
        os.makedirs(ws)
        os.makedirs(ia_root)
        warnings = check_paths(home, ws, ai_root=ia_root)
        self.assertEqual(len(warnings), 1)

    def test_sin_ia_root_no_avisa(self):
        home = os.path.join(self.base, "homecfg")
        ws = os.path.join(self.base, "afuera")
        os.makedirs(home)
        os.makedirs(ws)
        self.assertEqual(check_paths(home, ws), [])

    def test_configuracion_valida_pasa(self):
        ia = os.path.join(self.base, "ia")
        ws = os.path.join(ia, "ofuscador")
        home = os.path.join(self.base, "homecfg")
        os.makedirs(ws)
        os.makedirs(home)
        self.assertEqual(check_paths(home, ws, ai_root=ia), [])


class TestEscrituraAtomica(ChatTestBase):
    """08 H.20: los temporales se crean en la carpeta del destino."""

    def test_temporal_en_la_misma_carpeta(self):
        chat = self.store.create("t", "g", "carpeta", [])
        calls = []
        original = os.replace

        def spy(src, dst):
            calls.append((src, dst))
            return original(src, dst)

        with mock.patch("os.replace", side_effect=spy):
            self.store.save(chat)
        self.assertTrue(calls)
        for src, dst in calls:
            self.assertEqual(
                os.path.dirname(os.path.abspath(src)),
                os.path.dirname(os.path.abspath(dst)),
            )
        remaining = [
            name
            for name in os.listdir(os.path.join(self.home, "chats"))
            if not name.endswith(".json")
        ]
        self.assertEqual(remaining, [])


if __name__ == "__main__":
    unittest.main()
