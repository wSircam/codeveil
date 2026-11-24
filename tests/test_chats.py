"""Chat tests: JSON round trip, ChatStore, check_paths, deletion with
marker and atomic writes.

Temporary directories are used for CODEVEIL_HOME and workspace_root.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from codeveil.chats import (
    MARKER_NAME,
    Chat,
    ChatError,
    ChatStore,
    atomic_write_text,
    check_paths,
)
from codeveil.errors import ErrorCode
from codeveil.mapping import Mapping


def build_chat() -> Chat:
    """Test chat with a complete map, block and turn."""
    mapping = Mapping()
    mapping.ensure_symbol("BookRepository", "Cls")
    mapping.ensure_symbol("api", "prop")
    mapping.ensure_string('"hello searching $title"')
    mapping.ensure_term("shop")
    mapping.ensure_file("BookRepository.kt", "Cls1.kt")
    chat = Chat(
        id="20261120-120000-abcd",
        title="search by language",
        goal="add language parameter",
        mode="folder",
        status="active",
        terms=["Marca Registrada"],
        mapping=mapping,
    )
    from codeveil.chats import BlockRecord, Turn

    record = BlockRecord(
        block_id="b1",
        filename_real="BookRepository.kt",
        label="",
        file_alias="Cls1.kt",
    )
    record.add_version("human", "class Cls1 {\n    fun fn1() {}\n}", 1)
    chat.blocks.append(record)
    chat.turns.append(
        Turn(n=1, role="message", text="real message", at="2026-11-20T12:00:00", meta={})
    )
    chat.resolved_new = ["NEW_old"]
    chat.control_hashes = {"PROMPT.md": "abc"}
    chat.workspace_path = "/tmp/does-not-exist"
    chat.unexpected = ["x.txt"]
    return chat


class TestRoundTrip(unittest.TestCase):
    """Chat makes a lossless JSON round trip."""

    def test_complete_roundtrip(self):
        chat = build_chat()
        data = chat.to_json()
        copy = Chat.from_json(data)
        self.assertEqual(json.loads(copy.to_json()), json.loads(data))

    def test_nested_map_is_kept(self):
        chat = build_chat()
        copy = Chat.from_json(chat.to_json())
        self.assertEqual(copy.mapping.to_json(), chat.mapping.to_json())
        self.assertEqual(copy.mapping.alias_of("BookRepository"), "Cls1")
        self.assertEqual(copy.mapping.ensure_string('"new"'), "STR_2")

    def test_archived_roundtrip(self):
        chat = build_chat()
        chat.archive("2026-11-01T10:00:00")
        copy = Chat.from_json(chat.to_json())
        self.assertEqual(copy.status, "archived")
        self.assertEqual(copy.archived_at, "2026-11-01T10:00:00")
        self.assertEqual(json.loads(copy.to_json()), json.loads(chat.to_json()))

    def test_legacy_pending_requests_key_is_ignored(self):
        data = json.loads(build_chat().to_json())
        data["pending_requests"] = ["- I need Cls3"]
        copy = Chat.from_json(json.dumps(data))
        self.assertFalse(hasattr(copy, "pending_requests"))
        self.assertNotIn("pending_requests", json.loads(copy.to_json()))

    def test_broken_json_gives_chat_error(self):
        with self.assertRaises(ChatError):
            Chat.from_json("{not json")


class ChatTestBase(unittest.TestCase):
    """Temporary directories for home and workspace."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = os.path.join(self._tmp.name, "home")
        self.workspace = os.path.join(self._tmp.name, "work")
        os.makedirs(self.home)
        self.store = ChatStore(self.home)


class TestChatStore(ChatTestBase):
    """Create, save, load, list and purge."""

    def test_create_save_load(self):
        chat = self.store.create("title", "goal", "folder", ["term"])
        chat.goal = "goal"
        self.store.save(chat)
        loaded = self.store.load(chat.id)
        self.assertEqual(loaded.title, "title")
        self.assertEqual(loaded.goal, "goal")
        self.assertEqual(loaded.terms, ["term"])
        self.assertEqual(json.loads(loaded.mapping.to_json())["version"], 1)

    def test_save_in_home_chats(self):
        chat = self.store.create("t", "g", "folder", [])
        self.store.save(chat)
        expected = os.path.join(self.home, "chats", chat.id + ".json")
        self.assertTrue(os.path.isfile(expected))

    def test_list_without_code(self):
        chat = self.store.create("title x", "secret goal", "folder", [])
        chat.goal = "private real goal"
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
                "profile",
                "status",
                "title",
                "title_auto",
                "updated",
            ],
        )
        self.assertNotIn("goal", json.dumps(item))

    def test_invalid_id_rejected(self):
        for bad in ("", "not-an-id", "../../etc", "20261120-120000-ZZZZ", "20261120-120000-abcd\n"):
            with self.assertRaises(ChatError) as caught:
                self.store.load(bad)
            self.assertEqual(caught.exception.code, ErrorCode.INVALID_CHAT_ID)

    def test_load_nonexistent(self):
        with self.assertRaises(ChatError) as caught:
            self.store.load("20261120-120000-abcd")
        self.assertEqual(caught.exception.code, ErrorCode.CHAT_NOT_FOUND)

    def test_invalid_mode(self):
        with self.assertRaises(ChatError) as caught:
            self.store.create("t", "g", "other", [])
        self.assertEqual(caught.exception.code, ErrorCode.INVALID_CHAT_MODE)
        with self.assertRaises(ChatError):
            self.store.create("t", "g", "carpeta", [])  # allow-spanish: old value must be rejected


class TestDelete(ChatTestBase):
    """Deleting a chat and its work folder."""

    def test_deletes_json_and_folder_with_marker(self):
        chat = self.store.create("t", "g", "folder", [])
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

    def test_without_marker_does_not_delete_the_folder(self):
        chat = self.store.create("t", "g", "folder", [])
        chat.workspace_path = os.path.join(self.workspace, chat.id)
        os.makedirs(chat.workspace_path)
        self.store.save(chat)
        warnings = self.store.delete(chat.id)
        self.assertTrue(os.path.isdir(chat.workspace_path))
        self.assertTrue(warnings)


class TestCheckPaths(unittest.TestCase):
    """check_paths rejects and warns."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = self._tmp.name

    def test_workspace_inside_home(self):
        home = os.path.join(self.base, "homecfg")
        ws = os.path.join(home, "ws")
        os.makedirs(ws)
        with self.assertRaises(ChatError):
            check_paths(home, ws)

    def test_home_inside_workspace(self):
        ws = os.path.join(self.base, "root")
        home = os.path.join(ws, "homecfg")
        os.makedirs(home)
        with self.assertRaises(ChatError):
            check_paths(home, ws)

    def test_equal(self):
        path = os.path.join(self.base, "same")
        os.makedirs(path)
        with self.assertRaises(ChatError):
            check_paths(path, path)

    def test_home_directory(self):
        import pathlib

        with self.assertRaises(ChatError):
            check_paths(self.base, str(pathlib.Path.home()))

    def test_inside_git_repo(self):
        repo = os.path.join(self.base, "repo")
        os.makedirs(os.path.join(repo, ".git"))
        ws = os.path.join(repo, "ws")
        home = os.path.join(repo, "home")
        os.makedirs(ws)
        os.makedirs(home)
        with self.assertRaises(ChatError):
            check_paths(home, ws)

    def test_home_inside_ai_root(self):
        ai_root = os.path.join(self.base, "ai")
        home = os.path.join(ai_root, "homecfg")
        ws = os.path.join(self.base, "work")
        os.makedirs(home)
        os.makedirs(ws)
        with self.assertRaises(ChatError):
            check_paths(home, ws, ai_root=ai_root)

    def test_aviso_workspace_fuera_de_ai_root(self):
        home = os.path.join(self.base, "homecfg")
        ws = os.path.join(self.base, "outside")
        ai_root = os.path.join(self.base, "ai")
        os.makedirs(home)
        os.makedirs(ws)
        os.makedirs(ai_root)
        warnings = check_paths(home, ws, ai_root=ai_root)
        self.assertEqual(len(warnings), 1)

    def test_without_ai_root_no_warning(self):
        home = os.path.join(self.base, "homecfg")
        ws = os.path.join(self.base, "outside")
        os.makedirs(home)
        os.makedirs(ws)
        self.assertEqual(check_paths(home, ws), [])

    def test_valid_configuration_passes(self):
        ia = os.path.join(self.base, "ai")
        ws = os.path.join(ia, "codeveil")
        home = os.path.join(self.base, "homecfg")
        os.makedirs(ws)
        os.makedirs(home)
        self.assertEqual(check_paths(home, ws, ai_root=ia), [])


class TestAtomicWrite(ChatTestBase):
    """Temporary files are created in the destination folder."""

    def test_temporary_in_the_same_folder(self):
        chat = self.store.create("t", "g", "folder", [])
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
