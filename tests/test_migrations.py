"""Schema versions and migrations of the CODEVEIL_HOME files."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest import mock

from codeveil import migrations
from codeveil.chat.chats import ChatError, ChatStore
from codeveil.configuration import settings
from codeveil.errors import ErrorCode
from codeveil.migrations import Format, FormatTooNew, MigrationError
from codeveil.service import start_service

from test_chats import build_chat


def _rename_name_to_title(data):
    data["title"] = data.pop("name")
    return data


def _add_tags(data):
    data.setdefault("tags", [])
    return data


DEMO = Format("demo.json", "schema_version", 3, {1: _rename_name_to_title, 2: _add_tags})


class TestUpgrade(unittest.TestCase):
    """upgrade applies the steps in order and stamps the version."""

    def test_current_version_is_untouched(self):
        data = {"schema_version": 3, "title": "a", "tags": []}
        result, changed = migrations.upgrade(DEMO, data)
        self.assertFalse(changed)
        self.assertIs(result, data)

    def test_steps_run_in_order(self):
        data = {"schema_version": 1, "name": "a"}
        result, changed = migrations.upgrade(DEMO, data)
        self.assertTrue(changed)
        self.assertEqual(result, {"schema_version": 3, "title": "a", "tags": []})
        # The input is not modified.
        self.assertEqual(data, {"schema_version": 1, "name": "a"})

    def test_missing_version_is_one(self):
        result, _ = migrations.upgrade(DEMO, {"name": "a"})
        self.assertEqual(result["schema_version"], 3)

    def test_newer_version_is_rejected(self):
        with self.assertRaises(FormatTooNew) as caught:
            migrations.upgrade(DEMO, {"schema_version": 4})
        self.assertEqual(caught.exception.code, ErrorCode.FORMAT_TOO_NEW)
        self.assertEqual(caught.exception.params, {"file": "demo.json"})

    def test_invalid_version_is_rejected(self):
        for value in ("2", 0, -1, True, 1.5, None):
            with self.subTest(value=value):
                with self.assertRaises(MigrationError) as caught:
                    migrations.upgrade(DEMO, {"schema_version": value})
                self.assertEqual(caught.exception.code, ErrorCode.FORMAT_INVALID_VERSION)

    def test_missing_step(self):
        fmt = Format("gap.json", "version", 3, {1: _add_tags})
        with self.assertRaises(MigrationError) as caught:
            migrations.upgrade(fmt, {"version": 1})
        self.assertEqual(caught.exception.code, ErrorCode.MIGRATION_FAILED)

    def test_failing_step(self):
        fmt = Format("bad.json", "version", 2, {1: _rename_name_to_title})
        with self.assertRaises(MigrationError) as caught:
            migrations.upgrade(fmt, {"version": 1})
        self.assertEqual(caught.exception.code, ErrorCode.MIGRATION_FAILED)

    def test_every_format_has_every_step(self):
        """A bumped format must register a step for each older version."""
        for fmt in migrations.FORMATS:
            with self.subTest(format=fmt.name):
                self.assertEqual(sorted(fmt.steps), list(range(1, fmt.current)))


class _Home(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = self._tmp.name
        self.addCleanup(self._tmp.cleanup)

    def write(self, name, data):
        with open(os.path.join(self.home, name), "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def read(self, name):
        with open(os.path.join(self.home, name), "r", encoding="utf-8") as handle:
            return json.load(handle)

    def backups(self):
        folder = os.path.join(self.home, migrations.BACKUP_DIR)
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


class TestMigrateFile(_Home):
    """migrate_file rewrites an old file after backing it up."""

    def write_json(self, path, data):
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def test_old_file_is_backed_up_and_rewritten(self):
        self.write("demo.json", {"schema_version": 1, "name": "a"})
        self.assertTrue(migrations.migrate_file(self.home, "demo.json", DEMO, self.write_json))
        self.assertEqual(self.read("demo.json"),
                         {"schema_version": 3, "title": "a", "tags": []})
        backups = self.backups()
        self.assertEqual(len(backups), 1)
        self.assertTrue(backups[0].startswith("demo.json.v1."))
        with open(os.path.join(self.home, "backups", backups[0]), encoding="utf-8") as handle:
            self.assertEqual(json.load(handle), {"schema_version": 1, "name": "a"})

    def test_current_file_is_not_touched(self):
        self.write("demo.json", {"schema_version": 3, "title": "a", "tags": []})
        self.assertFalse(migrations.migrate_file(self.home, "demo.json", DEMO, self.write_json))
        self.assertEqual(self.backups(), [])

    def test_missing_or_malformed_file_is_left_alone(self):
        self.assertFalse(migrations.migrate_file(self.home, "demo.json", DEMO, self.write_json))
        with open(os.path.join(self.home, "demo.json"), "w", encoding="utf-8") as handle:
            handle.write("{broken")
        self.assertFalse(migrations.migrate_file(self.home, "demo.json", DEMO, self.write_json))

    def test_failed_migration_keeps_the_file(self):
        fmt = Format("demo.json", "version", 2, {1: _rename_name_to_title})
        self.write("demo.json", {"version": 1})
        with self.assertRaises(MigrationError):
            migrations.migrate_file(self.home, "demo.json", fmt, self.write_json)
        self.assertEqual(self.read("demo.json"), {"version": 1})


class TestConfigVersion(_Home):
    """config.json carries schema_version; a newer one blocks startup and saving."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch("codeveil.chat.chats._temp_dir",
                             return_value=os.path.join(self.home, "temp"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_write_config_stamps_the_version(self):
        settings.write_config(self.home, {"timeout": 9, "schema_version": 99})
        data = self.read("config.json")
        self.assertEqual(list(data)[:2], ["_warning", "schema_version"])
        self.assertEqual(data["schema_version"], migrations.CONFIG.current)
        self.assertEqual(data["timeout"], 9)

    def test_unversioned_config_starts(self):
        self.write("config.json", {"timeout": 9})
        with mock.patch.object(ChatStore, "maintain", lambda *a, **k: None):
            service = start_service(self.home)
        self.assertEqual(service.config["timeout"], 9)
        self.assertEqual(self.backups(), [])

    def test_newer_config_blocks_startup(self):
        self.write("config.json", {"schema_version": migrations.CONFIG.current + 1})
        with self.assertRaises(FormatTooNew) as caught:
            start_service(self.home)
        self.assertEqual(caught.exception.params, {"file": "config.json"})

    def test_newer_keys_index_blocks_startup(self):
        self.write("keys.json", {"version": migrations.KEYS_INDEX.current + 1, "keys": {}})
        with self.assertRaises(FormatTooNew) as caught:
            start_service(self.home)
        self.assertEqual(caught.exception.params, {"file": "keys.json"})

    def test_newer_config_is_not_overwritten_by_settings(self):
        self.write("config.json", {"schema_version": migrations.CONFIG.current + 1})
        with self.assertRaises(FormatTooNew):
            settings.read_raw_config(self.home)

    def test_old_config_is_migrated_at_startup(self):
        self.write("config.json", {"timeout": 9})

        def step(data):
            data["timeout"] = data["timeout"] + 1
            return data

        fmt = Format("config.json", "schema_version", 2, {1: step})
        with mock.patch.object(migrations, "CONFIG", fmt), \
                mock.patch.object(ChatStore, "maintain", lambda *a, **k: None):
            service = start_service(self.home)
            data = self.read("config.json")
        self.assertEqual(service.config["timeout"], 10)
        self.assertEqual(data["schema_version"], 2)
        self.assertEqual(len(self.backups()), 1)


class TestChatVersion(unittest.TestCase):
    """Chats are migrated in memory when loaded; newer chats are rejected."""

    def test_newer_chat_is_rejected(self):
        data = json.loads(build_chat().to_json())
        data["version"] = migrations.CHAT.current + 1
        with self.assertRaises(ChatError) as caught:
            type(build_chat()).from_json(json.dumps(data))
        self.assertEqual(caught.exception.code, ErrorCode.FORMAT_TOO_NEW)

    def test_newer_chat_map_is_rejected(self):
        data = json.loads(build_chat().to_json())
        data["mapping"]["version"] = migrations.MAP.current + 1
        with self.assertRaises(ChatError) as caught:
            type(build_chat()).from_json(json.dumps(data))
        self.assertEqual(caught.exception.code, ErrorCode.FORMAT_TOO_NEW)

    def test_old_chat_is_upgraded_on_load(self):
        chat = build_chat()
        data = json.loads(chat.to_json())
        data["version"] = 1
        data["title"] = "old"

        def step(item):
            item["title"] = item["title"] + " (migrated)"
            return item

        fmt = Format("chat", "version", 2, {1: step})
        with mock.patch.object(migrations, "CHAT", fmt):
            loaded = type(chat).from_json(json.dumps(data))
        self.assertEqual(loaded.title, "old (migrated)")


if __name__ == "__main__":
    unittest.main()


class TestLegacySpanishChat(unittest.TestCase):
    """Chats saved before the code was translated (version 2, Spanish keys)."""

    LEGACY = {
        "version": 2,
        "turns": [
            {"n": 1, "role": "mensaje", "text": "hi", "meta": {  # allow-spanish
                "nuevos": ["Cls1.kt"], "actualizados": [], "sin_cambios": [],
                "enviados": [["Cls1.kt", "class Cls1"]], "rebuild": False,
                "proveedor": "p", "modelo": "m",  # allow-spanish
                "revision": {"kept": {"corto": ["id"], "acceso_vistas": ["x"], "android": ["View"]}}}},
            {"n": 2, "role": "respuesta", "text": "ok", "meta": {  # allow-spanish
                "modelo": "m", "proveedor": "p", "tokens": {"entrada": 10, "salida": 3}}},  # allow-spanish
            {"n": 3, "role": "message", "text": ".", "meta": {"sent": [], "unchanged": []}},
        ],
        "blocks": [{"block_id": "b1", "versions": [{"n": 1, "origin": "humano", "turn": 1}]}],
    }

    def test_roles_and_keys_become_english(self):
        data, changed = migrations.upgrade(migrations.CHAT, self.LEGACY)
        self.assertTrue(changed)
        self.assertEqual(data["version"], migrations.CHAT.current)
        self.assertEqual([t["role"] for t in data["turns"]], ["message", "response", "message"])
        first = data["turns"][0]["meta"]
        self.assertEqual(first["sent"], [["Cls1.kt", "class Cls1"]])
        self.assertEqual((first["new"], first["unchanged"], first["provider"], first["model"]),
                         (["Cls1.kt"], [], "p", "m"))
        self.assertEqual(first["review"]["kept"], {"short": ["id"], "view_access": ["x"],
                                                   "android": ["View"]})
        self.assertEqual(data["turns"][1]["meta"]["tokens"], {"input": 10, "output": 3})
        self.assertEqual(data["blocks"][0]["versions"][0]["origin"], "human")
        # The input is left as it was.
        self.assertEqual(self.LEGACY["turns"][0]["role"], "mensaje")  # allow-spanish

    def test_english_keys_win_over_legacy_ones(self):
        data = {"version": 2, "turns": [{"n": 1, "role": "message", "text": "",
                                          "meta": {"sent": [["A.kt", "x"]], "enviados": []}}]}
        upgraded, _ = migrations.upgrade(migrations.CHAT, data)
        self.assertEqual(upgraded["turns"][0]["meta"]["sent"], [["A.kt", "x"]])
