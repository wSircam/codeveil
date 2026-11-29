"""config.json keys: loading, defaults, maintenance days, provider
resolution, view access and server startup."""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from codeveil.web import server
from codeveil.chat.chats import ChatStore
from codeveil.configuration.config import (
    load_config, maintenance_days, model_for_page, model_reasoning,
)
from codeveil.providers.client import resolve

SAMPLE = {
    "providers": [{
        "name": "local", "type": "anthropic", "baseURL": "http://127.0.0.1:1",
        "models": [{"id": "m1", "name": "One", "reasoning_display": "final",
                    "reasoning_effort": "default"}],
        "timeout": 7, "max_tokens": 99,
    }],
    "default_model": {"provider": "local", "model": "m1"},
    "timeout": 33,
    "chat_archive_after_days": 4,
    "chat_delete_after_archived_days": 40,
    "view_access": ["view_binding"],
    "port": 9001,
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
        self.assertEqual(config["port"], 8765)
        self.assertEqual(config["chat_archive_after_days"], 7)
        self.assertEqual(config["providers"], [])
        for key in ("puerto", "dias", "proveedores"):
            self.assertNotIn(key, config)

    def test_defaults(self):
        config = self.load({})
        self.assertEqual(config["port"], 8765)
        self.assertEqual(config["chat_archive_after_days"], 7)
        self.assertEqual(config["chat_delete_after_archived_days"], 30)
        self.assertEqual(config["timeout"], 120)
        self.assertEqual(config["providers"], [])
        for key in ("default_mode", "workspace_root", "cli_instructions_filename",
                    "ignore_files"):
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
        self.assertEqual(load_config(Path(self.home))["port"], 8765)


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
    """launch_server reads port and the maintenance days and runs the
    maintenance at startup."""

    def launch(self, data):
        self.write(dict(data))
        cases = {}

        def create(home, config, port):
            cases["port"] = port
            raise OSError("busy")

        def maintain(_store, archive, delete):
            cases["days"] = (archive, delete)
            return {"archived": [], "deleted": []}

        with mock.patch.dict(os.environ, {"CODEVEIL_HOME": self.home}), \
                mock.patch.object(server, "create_server", create), \
                mock.patch.object(ChatStore, "maintain", maintain), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            code = server.launch_server()
        self.assertEqual(code, 1, output.getvalue())
        return cases

    def test_keys(self):
        cases = self.launch({"port": 9123, "chat_archive_after_days": 11,
                             "chat_delete_after_archived_days": 22})
        self.assertEqual(cases, {"port": 9123, "days": (11, 22)})

    def test_defaults(self):
        self.assertEqual(self.launch({}), {"port": 8765, "days": (7, 30)})


class TestLaunchOpensBrowser(_Home):
    """launch_server opens the printed launch URL unless told not to."""

    URL = "http://127.0.0.1:1/?t=secret"

    def launch(self, opener, **kwargs):
        self.write({})

        class FakeServer:
            def launch_url(self):
                return TestLaunchOpensBrowser.URL

            def serve_forever(self):
                raise KeyboardInterrupt

            def server_close(self):
                pass

        with mock.patch.dict(os.environ, {"CODEVEIL_HOME": self.home}),                 mock.patch.object(server, "create_server", lambda *a: FakeServer()),                 mock.patch.object(ChatStore, "maintain", lambda *a: None),                 mock.patch("webbrowser.open", opener),                 contextlib.redirect_stdout(io.StringIO()) as output:
            code = server.launch_server(**kwargs)
        self.assertEqual(code, 0)
        self.assertIn(self.URL, output.getvalue())

    def test_opens_by_default(self):
        opener = mock.Mock(return_value=True)
        self.launch(opener)
        opener.assert_called_once_with(self.URL)

    def test_no_open(self):
        opener = mock.Mock()
        self.launch(opener, open_browser=False)
        opener.assert_not_called()

    def test_open_failure_is_ignored(self):
        self.launch(mock.Mock(side_effect=RuntimeError("no browser")))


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
