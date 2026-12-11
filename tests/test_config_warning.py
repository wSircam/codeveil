"""config.json always starts with the `_warning` key (write_config)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from codeveil.configuration import settings
from codeveil.configuration.config import load_config
from codeveil.configuration.settings import CONFIG_WARNING, write_config


class ConfigWarningTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = self._tmp.name
        self.path = os.path.join(self.home, "config.json")

    def tearDown(self):
        self._tmp.cleanup()

    def read_text(self):
        with open(self.path, "r", encoding="utf-8") as handle:
            return handle.read()

    def read(self):
        return json.loads(self.read_text())

    def test_warning_is_first_key(self):
        write_config(self.home, {"timeout": 30, "own_key": {"x": 1}})
        data = self.read()
        self.assertEqual(list(data)[0], "_warning")
        self.assertEqual(data["_warning"], CONFIG_WARNING)
        self.assertEqual(data["timeout"], 30)
        self.assertEqual(data["own_key"], {"x": 1})
        self.assertTrue(self.read_text().startswith('{\n  "_warning": '))

    def test_edited_or_moved_warning_is_restored(self):
        write_config(self.home, {"a": 1, "_warning": "edited", "b": 2})
        data = self.read()
        self.assertEqual(list(data), ["_warning", "schema_version", "a", "b"])
        self.assertEqual(data["_warning"], CONFIG_WARNING)

    def test_save_system_instruction_restores_deleted_warning(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump({"unknown": "kept"}, handle)
        app = SimpleNamespace(home=self.home, config={})
        settings.save_system_instruction(app, "en", "text")
        data = self.read()
        self.assertEqual(list(data)[0], "_warning")
        self.assertEqual(data["_warning"], CONFIG_WARNING)
        self.assertEqual(data["unknown"], "kept")
        self.assertEqual(data["system_instructions"], {"en": "text"})

    def test_load_ignores_warning(self):
        write_config(self.home, {"timeout": 45})
        config = load_config(Path(self.home))
        self.assertEqual(config["timeout"], 45)


if __name__ == "__main__":
    unittest.main()
