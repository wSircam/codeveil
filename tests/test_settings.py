"""Settings from the page: /api/settings, write-only API key and
"Test connection".

Tool server in a thread (ServerBase of test_server) and a local fake
provider (FakeProvider of test_api) for ok, 401 and timeout. It is
verified that the key never comes back to the page or to the output.
"""

from __future__ import annotations

import json
import os
import stat
import unittest
from unittest import mock

from codeveil.errors import ErrorCode
from codeveil.web.server import STATIC_FILES, WEB_DIR

from test_api import KEY, FakeProvider
from test_server import ServerBase

PREVIOUS = {
    "workspace_root": "PREVIOUS_PATH",
    "port": 9999,
    "view_access": ["view_binding"],
    "own_key": {"x": 1},
}


def provider_payload(name="fake", url="http://127.0.0.1:1/v1", kind="openai", **extra):
    data = {
        "name": name,
        "type": kind,
        "baseURL": url,
        "models": [{"id": "model-one", "name": "Model one"}],
    }
    data.update(extra)
    return data


def settings_payload(*providers, **extra):
    data = {
        "providers": list(providers),
        "default_model": None,
        "timeout": 60,
        "chat_archive_after_days": 5,
        "chat_delete_after_archived_days": 40,
        "terms": [],
        "user": [],
    }
    data.update(extra)
    return data


class BaseSettings(ServerBase):
    def setUp(self):
        super().setUp()
        self.responses_text = ""

    def call(self, method, path, body=None, expected=200):
        if method == "GET":
            status, _, data = self.get(path)
        elif method == "DELETE":
            status, _, data = self.request("DELETE", path, token=self.token)
        else:
            status, _, data = self.post(path, body if body is not None else {})
        text = data.decode("utf-8")
        self.responses_text += text
        self.assertEqual(status, expected, text)
        return json.loads(text)

    def config_on_disk(self):
        with open(os.path.join(self.home, "config.json"), "r", encoding="utf-8") as handle:
            return json.load(handle)

    def save(self, data, expected=200):
        return self.call("POST", "/api/settings", data, expected)

    def key_path(self, name="fake"):
        return os.path.join(self.home, "api_key_%s.txt" % name)


class TestSettingsSecurity(BaseSettings):
    def test_token_and_host(self):
        for method, path in (("GET", "/api/settings"), ("POST", "/api/settings"),
                             ("POST", "/api/settings/key"), ("POST", "/api/settings/test"),
                             ("DELETE", "/api/settings/key/fake")):
            status, _, _ = self.request(method, path, token=None)
            self.assertEqual(status, 403, path)
            status, _, _ = self.request(method, path, token=self.token, host="evil.com")
            self.assertEqual(status, 403, path)

    def test_body_limit(self):
        raw = b"{" + b" " * (6 * 1024 * 1024) + b"}"
        status, _, _ = self.post("/api/settings", raw=raw)
        self.assertEqual(status, 413)

    def test_static_files_and_page(self):
        for name in ("settings.js", "settings_providers.js", "settings_nav.js"):
            self.assertIn(name, STATIC_FILES)
            status, _, _ = self.get("/static/" + name)
            self.assertEqual(status, 200)
        with open(os.path.join(str(WEB_DIR), "index.html"), encoding="utf-8") as handle:
            html = handle.read()
        self.assertIn('id="btn-settings"', html)
        self.assertIn('<dialog id="dialog-settings"', html)
        self.assertLess(html.index("/settings.js"), html.index("app.js"))
        with open(os.path.join(str(WEB_DIR), "settings_providers.js"), encoding="utf-8") as handle:
            js = handle.read()
        # Key field: masked with CSS (type text) so the password manager
        # does not detect it, with a "password" fallback if the browser
        # does not support -webkit-text-security; no autocomplete
        # ("new-password" made Chrome suggest passwords) and cleared on save.
        self.assertIn('"-webkit-text-security", "disc"', js)
        self.assertIn('? "text" : "password"', js)
        self.assertIn('field.autocomplete = "off"', js)
        self.assertNotIn('"new-password"', js)
        self.assertIn('"data-1p-ignore"', js)
        self.assertIn('field.value = ""', js)
        with open(os.path.join(str(WEB_DIR), "style.css"), encoding="utf-8") as handle:
            self.assertIn(".st-key-field { -webkit-text-security: disc; }", handle.read())


class TestSaveSettings(BaseSettings):
    def test_save_reloads_without_restart_and_keeps_the_rest(self):
        with open(os.path.join(self.home, "config.json"), "w", encoding="utf-8") as handle:
            json.dump(PREVIOUS, handle)
        initial = self.call("GET", "/api/config")
        self.assertEqual(initial["providers"], [])
        data = settings_payload(
            provider_payload(max_tokens=2000, timeout=30),
            default_model={"provider": "fake", "model": "model-one"},
            terms=["Acme", " Acme ", "Project X"],
            user=["MyName"],
            workspace_root="C:/other", port=1, ai_root="C:/", view_access=[],
        )
        response = self.save(data)
        self.assertTrue(response["ok"])
        disk = self.config_on_disk()
        for key, value in PREVIOUS.items():
            self.assertEqual(disk[key], value, key)
        self.assertNotIn("ai_root", disk)
        self.assertEqual(disk["providers"][0]["max_tokens"], 2000)
        self.assertEqual(disk["providers"][0]["name"], "fake")
        self.assertEqual(disk["providers"][0]["models"][0]["name"], "Model one")
        self.assertEqual(disk["default_model"], {"provider": "fake", "model": "model-one"})
        self.assertEqual(disk["timeout"], 60)
        self.assertEqual(disk["chat_archive_after_days"], 5)
        self.assertEqual(disk["chat_delete_after_archived_days"], 40)
        self.assertEqual(self.server.app.config["chat_archive_after_days"], 5)
        self.assertEqual(self.server.app.config["chat_delete_after_archived_days"], 40)
        # In-memory reload: /api/config already offers the model.
        config = self.call("GET", "/api/config")
        self.assertEqual(config["providers"][0]["name"], "fake")
        self.assertEqual(config["default_model"]["model"], "model-one")
        self.assertEqual(config["terms_txt"], ["Acme", "Project X"])
        self.assertEqual(config["user_txt"], ["MyName"])
        # The page does not change the port.
        self.assertEqual(self.server.app.config["port"], 8765)
        # Atomic write: no stray temporary files.
        self.assertEqual(
            sorted(os.listdir(self.home)),
            ["config.json", "terms.txt", "user.txt"],
        )

    def test_view_and_days(self):
        with open(os.path.join(self.home, "config.json"), "w", encoding="utf-8") as handle:
            json.dump({"chat_archive_after_days": 12}, handle)
        from codeveil.configuration.config import load_config
        from pathlib import Path

        self.server.app.config = load_config(Path(self.home))
        view = self.call("GET", "/api/settings")
        self.assertEqual(view["chat_archive_after_days"], 12)
        self.assertEqual(view["chat_delete_after_archived_days"], 30)
        self.assertEqual(view["timeout"], 120)
        for key in ("providers", "default_model", "terms", "user", "orphan_keys"):
            self.assertIn(key, view)

    def test_day_ranges(self):
        self.save(settings_payload(chat_archive_after_days=3650,
                                   chat_delete_after_archived_days=1))
        disk = self.config_on_disk()
        self.assertEqual(disk["chat_archive_after_days"], 3650)
        self.assertEqual(disk["chat_delete_after_archived_days"], 1)
        for bad in (0, 3651, "three", 2.5, True, -4):
            for field in ("chat_archive_after_days", "chat_delete_after_archived_days"):
                response = self.save(settings_payload(**{field: bad}), expected=400)
                self.assertIn("days", response["error"]["message"])
        # Empty: default values.
        self.save(settings_payload(chat_archive_after_days="",
                                   chat_delete_after_archived_days=None))
        disk = self.config_on_disk()
        self.assertEqual(disk["chat_archive_after_days"], 7)
        self.assertEqual(disk["chat_delete_after_archived_days"], 30)

    def test_auto_title_defaults_to_on_and_persists(self):
        self.assertTrue(self.call("GET", "/api/settings")["auto_title"])
        self.assertTrue(self.call("GET", "/api/config")["auto_title"])
        # Absent from the payload: default true.
        self.save(settings_payload())
        self.assertTrue(self.config_on_disk()["auto_title"])
        self.save(settings_payload(auto_title=False))
        self.assertIs(self.config_on_disk()["auto_title"], False)
        self.assertIs(self.call("GET", "/api/settings")["auto_title"], False)
        self.assertIs(self.call("GET", "/api/config")["auto_title"], False)
        self.assertIs(self.server.app.config["auto_title"], False)
        self.save(settings_payload(auto_title=True))
        self.assertIs(self.config_on_disk()["auto_title"], True)
        self.assertTrue(self.call("GET", "/api/settings")["auto_title"])

    def test_auto_title_must_be_a_boolean(self):
        for bad in ("false", 0, 1, "", [], {}):
            response = self.save(settings_payload(auto_title=bad), expected=400)
            self.assertEqual(response["error"]["code"], ErrorCode.SETTING_NOT_BOOLEAN, bad)
        self.assertFalse(os.path.exists(os.path.join(self.home, "config.json")))

    def test_list_without_changes_keeps_comments(self):
        path = os.path.join(self.home, "terms.txt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("# my terms\nAcme\n")
        self.save(settings_payload(terms=["Acme"]))
        with open(path, encoding="utf-8") as handle:
            self.assertIn("# my terms", handle.read())

    def test_validation(self):
        cases = [
            (settings_payload(provider_payload(name="with space")), ErrorCode.INVALID_PROVIDER_NAME),
            (settings_payload(provider_payload(name="../x")), ErrorCode.INVALID_PROVIDER_NAME),
            (settings_payload(provider_payload(kind="other")), ErrorCode.INVALID_PROVIDER_TYPE),
            (settings_payload(provider_payload(url="http://example.com/v1")),
             ErrorCode.BASE_URL_REQUIRES_HTTPS),
            (settings_payload(provider_payload(url="ftp://127.0.0.1/v1")), ErrorCode.INVALID_BASE_URL),
            (settings_payload(provider_payload(url="https://user:pw@example.com/v1")),
             ErrorCode.INVALID_BASE_URL),
            (settings_payload(provider_payload(kind="anthropic", url="https://api.example.com/v1")),
             ErrorCode.ANTHROPIC_BASE_URL_NO_V1),
            (settings_payload(provider_payload(), provider_payload(name="FAKE")),
             ErrorCode.DUPLICATE_PROVIDER_NAME),
            (settings_payload(provider_payload(models=[])), ErrorCode.MODELS_REQUIRED),
            (settings_payload(provider_payload(models=[{"id": "a"}, {"id": "a"}])),
             ErrorCode.DUPLICATE_MODEL_ID),
            (settings_payload(provider_payload(max_tokens="abc")), ErrorCode.SETTING_NOT_NUMBER),
            (settings_payload(provider_payload(timeout=0)), ErrorCode.SETTING_OUT_OF_RANGE),
            (settings_payload(provider_payload(),
                              default_model={"provider": "fake", "model": "other"}),
             ErrorCode.DEFAULT_MODEL_NOT_CONFIGURED),
            (settings_payload(chat_archive_after_days=0), ErrorCode.SETTING_OUT_OF_RANGE),
            (settings_payload(chat_archive_after_days="three"), ErrorCode.SETTING_NOT_NUMBER),
            (settings_payload(chat_delete_after_archived_days=3651),
             ErrorCode.SETTING_OUT_OF_RANGE),
            (settings_payload(timeout=True), ErrorCode.SETTING_NOT_NUMBER),
            (settings_payload(terms=["line\twith control"]), ErrorCode.SETTING_INVALID_TEXT),
            ({"providers": "not a list"}, ErrorCode.INVALID_PROVIDERS_LIST),
        ]
        for data, code in cases:
            response = self.save(data, expected=400)
            self.assertEqual(response["error"]["code"], code, data)
            self.assertTrue(response["error"]["message"])
        self.assertFalse(os.path.exists(os.path.join(self.home, "config.json")))
        self.assertEqual(self.server.app.config["providers"], [])

    def test_malformed_config_is_not_overwritten(self):
        path = os.path.join(self.home, "config.json")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{broken")
        response = self.save(settings_payload(), expected=409)
        self.assertEqual(response["error"]["code"], ErrorCode.CONFIG_MALFORMED)
        with open(path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "{broken")


class TestApiKey(BaseSettings):
    def setUp(self):
        super().setUp()
        self.save(settings_payload(provider_payload()))

    def test_write_only_key(self):
        response = self.call("POST", "/api/settings/key", {"provider": "other", "key": KEY}, 400)
        self.assertEqual(response["error"]["code"], ErrorCode.PROVIDER_NOT_SAVED)
        response = self.call("POST", "/api/settings/key", {"provider": "fake", "key": "  " + KEY + "\n"})
        self.assertEqual(response["key"]["status"], "file")
        with open(self.key_path(), encoding="utf-8") as handle:
            self.assertEqual(handle.read().strip(), KEY)
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(os.stat(self.key_path()).st_mode), 0o600)
        view = self.call("GET", "/api/settings")
        self.assertEqual(view["providers"][0]["key"]["status"], "file")
        self.call("GET", "/api/config")
        status, _, html = self.page()
        self.assertEqual(status, 200)
        self.responses_text += html.decode("utf-8")
        for fragment in (KEY, KEY[-4:], KEY[:8]):
            self.assertNotIn(fragment, self.responses_text)
            self.assertNotIn(fragment, self.output)
        self.assertNotIn(KEY, json.dumps(self.config_on_disk()))

    def test_invalid_key_is_not_quoted(self):
        for key in ("with space-secret", "", "x" * 5000, "accent-\u00f1"):
            response = self.call("POST", "/api/settings/key", {"provider": "fake", "key": key}, 400)
            self.assertNotIn("secret", response["error"]["message"])
        self.assertFalse(os.path.exists(self.key_path()))

    def test_key_is_cleaned_when_copied(self):
        # Inner line breaks, invisible characters, BOM, NBSP and Bearer prefix.
        for pasted in (
            KEY[:10] + "\r\n" + KEY[10:],
            "\ufeff" + KEY + "\u200b",
            "\u00a0" + KEY + "\u00a0",
            "Bearer " + KEY,
            "bearer\t" + KEY + "\n",
        ):
            self.call("POST", "/api/settings/key", {"provider": "fake", "key": pasted})
            with open(self.key_path(), encoding="utf-8") as handle:
                self.assertEqual(handle.read().strip(), KEY)

    def test_invalid_key_says_where_without_quoting_it(self):
        response = self.call(
            "POST", "/api/settings/key", {"provider": "fake", "key": "abc secret"}, 400
        )
        self.assertEqual(response["error"]["code"], ErrorCode.API_KEY_HAS_SPACE)
        self.assertEqual(response["error"]["params"], {"position": 4, "length": 10})
        self.assertIn("position 4 of 10", response["error"]["message"])
        self.assertNotIn("secret", response["error"]["message"])
        response = self.call(
            "POST", "/api/settings/key", {"provider": "fake", "key": "abc\u00f1secret"}, 400
        )
        self.assertEqual(response["error"]["code"], ErrorCode.API_KEY_BAD_CHARACTER)
        self.assertIn("position 4 of 10", response["error"]["message"])
        self.assertNotIn("secret", response["error"]["message"])
        self.assertFalse(os.path.exists(self.key_path()))

    def test_delete_key(self):
        self.call("POST", "/api/settings/key", {"provider": "fake", "key": KEY})
        response = self.call("DELETE", "/api/settings/key/fake")
        self.assertEqual(response["key"]["status"], "not_configured")
        self.assertFalse(os.path.exists(self.key_path()))
        response = self.call("DELETE", "/api/settings/key/fake", expected=404)
        self.assertEqual(response["error"]["code"], ErrorCode.API_KEY_NOT_FOUND)
        self.call("DELETE", "/api/settings/key/..%2Fconfig", expected=400)

    def test_environment_variable(self):
        with mock.patch.dict(os.environ, {"CODEVEIL_API_KEY_FAKE": KEY}):
            view = self.call("GET", "/api/settings")
            info = view["providers"][0]["key"]
            self.assertEqual(info, {"status": "env", "variable": "CODEVEIL_API_KEY_FAKE"})
            response = self.call("DELETE", "/api/settings/key/fake", expected=409)
            self.assertEqual(response["error"]["code"], ErrorCode.API_KEY_FROM_ENV)
            self.assertEqual(response["error"]["params"], {"variable": "CODEVEIL_API_KEY_FAKE"})
            self.assertIn("environment variable", response["error"]["message"])
        self.assertNotIn(KEY, self.responses_text)

    def test_removing_a_provider_does_not_delete_its_key(self):
        self.call("POST", "/api/settings/key", {"provider": "fake", "key": KEY})
        response = self.save(settings_payload())
        self.assertEqual(response["settings"]["orphan_keys"], ["fake"])
        self.assertTrue(os.path.exists(self.key_path()))
        self.call("DELETE", "/api/settings/key/fake")
        self.assertEqual(self.call("GET", "/api/settings")["orphan_keys"], [])


class TestConnectionTest(BaseSettings):
    def prepare(self, mode="ok", delay=0.0, kind="openai", timeout=None):
        fake = FakeProvider(kind=kind, mode=mode, delay=delay)
        self.addCleanup(fake.close)
        extra = {"timeout": timeout} if timeout else {}
        self.save(settings_payload(provider_payload(url=fake.base_url(), kind=kind, **extra)))
        self.call("POST", "/api/settings/key", {"provider": "fake", "key": KEY})
        return fake

    def ping(self):
        return self.call("POST", "/api/settings/test", {"provider": "fake", "model": "model-one"})

    def test_ok_minimal_request(self):
        for kind in ("openai", "anthropic"):
            fake = self.prepare(kind=kind)
            response = self.ping()
            self.assertTrue(response["ok"], response)
            self.assertIn("connection OK", response["message"])
            body = fake.received[-1]["body"]
            self.assertEqual(body["max_tokens"], 16)
            self.assertEqual(body["messages"][-1], {"role": "user", "content": "ping"})
        self.assertNotIn(KEY, self.output)

    def test_provider_error_is_passed_through_verbatim(self):
        fake = self.prepare(mode="401")
        response = self.ping()
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"], {
            "code": ErrorCode.PROVIDER_ERROR,
            "status": 401,
            "message": json.dumps(fake.response()[1]),
        })

    def test_timeout(self):
        self.prepare(delay=1.5, timeout=1)
        response = self.ping()
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["code"], ErrorCode.PROVIDER_TIMEOUT)
        self.assertIn("timed out", response["error"]["message"])

    def test_without_key_and_without_provider(self):
        fake = FakeProvider()
        self.addCleanup(fake.close)
        self.save(settings_payload(provider_payload(url=fake.base_url())))
        response = self.ping()
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["code"], ErrorCode.API_KEY_MISSING)
        self.assertIn("API key is missing", response["error"]["message"])
        self.assertEqual(fake.received, [])
        response = self.call("POST", "/api/settings/test", {"provider": "nothing"})
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["code"], ErrorCode.PROVIDER_NOT_SAVED)


class TestReasoningPerModel(BaseSettings):
    """Settings > Providers and models: "Reasoning: display" (hidden, final,
    live) and "Reasoning: effort" (default, low, medium, high)."""

    def with_reasoning(self, display, effort, **extra):
        data = provider_payload(**extra)
        data["models"][0].update(reasoning_display=display, reasoning_effort=effort)
        return data

    def test_save_and_the_page_sees_the_same_values(self):
        response = self.save(settings_payload(self.with_reasoning("live", "high")))
        self.assertEqual(self.config_on_disk()["providers"][0]["models"][0], {
            "id": "model-one", "name": "Model one",
            "reasoning_display": "live", "reasoning_effort": "high"})
        for model in (response["settings"]["providers"][0]["models"][0],
                      self.call("GET", "/api/config")["providers"][0]["models"][0]):
            self.assertEqual(model["reasoning_display"], "live")
            self.assertEqual(model["reasoning_effort"], "high")
            self.assertNotIn("reasoning", model)

    def test_invalid_value(self):
        response = self.save(settings_payload(self.with_reasoning("always", "default")), expected=400)
        self.assertEqual(response["error"]["code"], ErrorCode.INVALID_REASONING_DISPLAY)
        response = self.save(settings_payload(self.with_reasoning("final", "maximum")), expected=400)
        self.assertEqual(response["error"]["code"], ErrorCode.INVALID_REASONING_EFFORT)
        # The old Spanish values are no longer accepted.
        self.save(settings_payload(self.with_reasoning("vivo", "defecto")), expected=400)

    def test_default_values(self):
        self.save(settings_payload(provider_payload()))
        model = self.config_on_disk()["providers"][0]["models"][0]
        self.assertEqual((model["reasoning_display"], model["reasoning_effort"]),
                         ("final", "default"))
        self.assertNotIn("reasoning", model)

    def test_test_with_effort_sends_the_field_without_max_tokens(self):
        fake = FakeProvider()
        self.addCleanup(fake.close)
        self.save(settings_payload(self.with_reasoning("final", "medium", url=fake.base_url())))
        self.call("POST", "/api/settings/key", {"provider": "fake", "key": KEY})
        response = self.call("POST", "/api/settings/test",
                             {"provider": "fake", "model": "model-one"})
        self.assertTrue(response["ok"], response)
        body = fake.received[-1]["body"]
        self.assertEqual(body["reasoning_effort"], "medium")
        self.assertNotIn("max_tokens", body)


if __name__ == "__main__":
    unittest.main()


class TestKeyClearedOnRetarget(BaseSettings):
    def setUp(self):
        super().setUp()
        self.save(settings_payload(
            provider_payload("fake", "https://api.one.example/v1"),
            provider_payload("other", "https://api.two.example/v1"),
        ))
        for name in ("fake", "other"):
            self.call("POST", "/api/settings/key", {"provider": name, "key": KEY})

    def resave(self, *providers):
        return self.save(settings_payload(*providers))

    def test_cleared_on_base_url_change(self):
        response = self.resave(
            provider_payload("fake", "https://evil.example/v1"),
            provider_payload("other", "https://api.two.example/v1"),
        )
        self.assertEqual(response["keys_cleared"], ["fake"])
        self.assertFalse(os.path.exists(self.key_path("fake")))
        self.assertTrue(os.path.exists(self.key_path("other")))
        self.assertEqual(response["settings"]["providers"][0]["key"]["status"], "not_configured")

    def test_cleared_on_type_change(self):
        response = self.resave(
            provider_payload("fake", "https://api.one.example", kind="anthropic"),
            provider_payload("other", "https://api.two.example/v1"),
        )
        self.assertEqual(response["keys_cleared"], ["fake"])
        self.assertFalse(os.path.exists(self.key_path("fake")))

    def test_kept_when_unchanged_or_other_fields_change(self):
        response = self.resave(
            provider_payload("fake", "https://api.one.example/v1/", timeout=30),
            provider_payload("other", "https://api.two.example/v1", max_tokens=100),
        )
        self.assertEqual(response["keys_cleared"], [])
        self.assertTrue(os.path.exists(self.key_path("fake")))
        self.assertTrue(os.path.exists(self.key_path("other")))
        response = self.resave(
            provider_payload("fake", "https://api.one.example/v1"),
            provider_payload("other", "https://api.two.example/v1"),
        )
        self.assertEqual(response["keys_cleared"], [])
