"""config.json keys: loading, defaults, maintenance days, provider
resolution, view access and the service startup."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from codeveil.chat.chats import ChatError, ChatStore
from codeveil.errors import ErrorCode
from codeveil.service import start_service
from codeveil.configuration.config import (
    load_config, maintenance_days, model_for_page, model_reasoning,
)
from codeveil.providers.client import resolve

SAMPLE = {
    "providers": [{
        "name": "local", "type": "anthropic", "baseURL": "http://localhost:1",
        "models": [{"id": "m1", "name": "One", "reasoning_display": "final",
                    "reasoning_effort": "default"}],
        "timeout": 7, "max_tokens": 99,
    }],
    "default_model": {"provider": "local", "model": "m1"},
    "timeout": 33,
    "chat_archive_after_days": 4,
    "chat_delete_after_archived_days": 40,
    "view_access": ["view_binding"],
    "ai_root": "ai",
    "teams": ["mmm"],
}


class _Home(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = self._tmp.name

    def write(self, data):
        with open(os.path.join(self.home, "config.json"), "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def load(self, data):
        self.write(data)
        return load_config(Path(self.home))


class TestMaintenanceDays(unittest.TestCase):
    def test_maintenance_days(self):
        self.assertEqual(maintenance_days({}), (7, 30))
        self.assertEqual(
            maintenance_days({"chat_archive_after_days": 2,
                              "chat_delete_after_archived_days": "15"}),
            (2, 15),
        )
        for bad in (0, 3651, "x", None, True, -1):
            self.assertEqual(
                maintenance_days({"chat_archive_after_days": bad,
                                  "chat_delete_after_archived_days": bad}),
                (7, 30),
            )


class TestLoadConfig(_Home):
    def test_keys(self):
        config = self.load(SAMPLE)
        for key, value in SAMPLE.items():
            self.assertEqual(config[key], value, key)

    def test_old_spanish_keys_are_ignored(self):
        config = self.load({"puerto": 1, "dias": 9, "proveedores": [{"nombre": "x"}]})  # allow-spanish: old keys must be ignored
        self.assertEqual(config["chat_archive_after_days"], 7)
        self.assertEqual(config["providers"], [])
        for key in ("puerto", "dias", "proveedores"):
            self.assertNotIn(key, config)

    def test_defaults(self):
        config = self.load({})
        self.assertEqual(config["chat_archive_after_days"], 7)
        self.assertEqual(config["chat_delete_after_archived_days"], 30)
        self.assertEqual(config["timeout"], 120)
        self.assertEqual(config["providers"], [])
        for key in ("default_mode", "workspace_root", "cli_instructions_filename",
                    "ignore_files", "port"):
            self.assertNotIn(key, config)
        self.assertIsNone(config["view_access"])

    def test_resolve_reads_the_config(self):
        target = resolve(self.load(SAMPLE))
        self.assertEqual((target.name, target.type, target.model), ("local", "anthropic", "m1"))
        self.assertEqual((target.timeout, target.max_tokens), (7.0, 99))

    def test_resolve_global_timeout(self):
        base = {"name": "p", "baseURL": "https://models.example.test/v1", "models": ["m"]}
        self.assertEqual(resolve(self.load({"providers": [base], "timeout": 44})).timeout, 44.0)

    def test_malformed_file_gives_defaults(self):
        with open(os.path.join(self.home, "config.json"), "w", encoding="utf-8") as handle:
            handle.write("{not json")
        self.assertEqual(load_config(Path(self.home)), load_config(Path(self.home, "none")))


class TestViewAccess(_Home):
    def names(self, data):
        from codeveil.android import view_access

        self.write(data)
        with mock.patch.dict(os.environ, {"CODEVEIL_HOME": self.home}):
            view_access._CONFIG["key"] = None
            return [p.name for p in view_access.active()]

    def test_view_access(self):
        self.assertEqual(self.names({"view_access": ["find_view_by_id"]}), ["find_view_by_id"])
        self.assertEqual(self.names({"view_access": []}), [])


class TestStartup(_Home):
    """start_service reads the config and the maintenance days, checks the
    location of CODEVEIL_HOME and runs the maintenance at startup."""

    def setUp(self):
        super().setUp()
        # The test home lives in Temp, which check_paths rejects as a home.
        patcher = mock.patch("codeveil.chat.chats._temp_dir",
                             return_value=os.path.join(self.home, "temp"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def start(self, data):
        self.write(dict(data))
        days = []

        def maintain(_store, archive, delete, chat_lock=None):
            days.append((archive, delete))
            return {"archived": [], "deleted": []}

        with mock.patch.object(ChatStore, "maintain", maintain):
            service = start_service(self.home)
        return service, days

    def test_keys(self):
        service, days = self.start({"chat_archive_after_days": 11,
                                    "chat_delete_after_archived_days": 22, "timeout": 9})
        self.assertEqual(days, [(11, 22)])
        self.assertEqual(service.config["timeout"], 9)
        self.assertEqual(service.home, self.home)

    def test_defaults(self):
        self.assertEqual(self.start({})[1], [(7, 30)])

    def test_home_from_the_environment(self):
        self.write({})
        with mock.patch.dict(os.environ, {"CODEVEIL_HOME": self.home}),                 mock.patch.object(ChatStore, "maintain", lambda *a, **k: None):
            self.assertEqual(start_service().home, self.home)

    def test_unsafe_home_is_rejected(self):
        with self.assertRaises(ChatError) as caught:
            self.start({"ai_root": os.path.dirname(self.home)})
        self.assertEqual(caught.exception.code, ErrorCode.PATHS_HOME_INSIDE_AI_ROOT)


class TestReasoningConfig(unittest.TestCase):
    def test_reasoning_values(self):
        self.assertEqual(model_reasoning({"id": "x"}), ("final", "default"))
        self.assertEqual(model_reasoning({"reasoning_display": "odd", "reasoning_effort": 3}),
                         ("final", "default"))
        self.assertEqual(model_reasoning({"reasoning_display": "live", "reasoning_effort": "low"}),
                         ("live", "low"))
        self.assertEqual(model_reasoning(None), ("final", "default"))

    def test_model_for_page(self):
        self.assertEqual(model_for_page("only-id"), {
            "id": "only-id", "name": "only-id",
            "reasoning_display": "final", "reasoning_effort": "default"})
        self.assertEqual(
            model_for_page({"id": "a", "name": "A", "reasoning_display": "hidden",
                            "reasoning_effort": "high"}),
            {"id": "a", "name": "A", "reasoning_display": "hidden", "reasoning_effort": "high"})


if __name__ == "__main__":
    unittest.main()
