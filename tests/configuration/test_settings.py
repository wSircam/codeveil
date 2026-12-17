"""Settings through the service: save and view, write-only API key and
"Test connection".

A service over a temporary CODEVEIL_HOME (ServiceHome of service_base)
and a local fake provider (FakeProvider of test_api) for ok, 401 and
timeout. It is verified that the key never comes back to the UI or to
the output.
"""

from __future__ import annotations

import json
import os
import unittest
from unittest import mock

from codeveil.configuration import settings_key
from codeveil.errors import ErrorCode
from codeveil.providers.client import ProviderError, read_api_key
from codeveil.providers import keystore

from service_base import ServiceHome
from test_api import KEY, FakeProvider

PREVIOUS = {
    "workspace_root": "PREVIOUS_PATH",
    "port": 9999,
    "view_access": ["view_binding"],
    "own_key": {"x": 1},
}


def provider_payload(name="fake", url="https://api.fake.example/v1", kind="openai", **extra):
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


class BaseSettings(ServiceHome):
    def config_on_disk(self):
        with open(os.path.join(self.home, "config.json"), "r", encoding="utf-8") as handle:
            return json.load(handle)

    def save(self, data, expected=200):
        return self.call(self.service.save_settings, data, expected=expected)

    def stored_key(self, name="fake"):
        """The key in the (in-memory) key store, or None."""
        try:
            return keystore.read(self.home, name)
        except keystore.KeyUnreadable:
            return None


class TestSaveSettings(BaseSettings):
    def test_save_reloads_without_restart_and_keeps_the_rest(self):
        with open(os.path.join(self.home, "config.json"), "w", encoding="utf-8") as handle:
            json.dump(PREVIOUS, handle)
        initial = self.call(self.service.config_json)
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
        self.assertEqual(self.service.config["chat_archive_after_days"], 5)
        self.assertEqual(self.service.config["chat_delete_after_archived_days"], 40)
        # In-memory reload: the configuration view already offers the model.
        config = self.call(self.service.config_json)
        self.assertEqual(config["providers"][0]["name"], "fake")
        self.assertEqual(config["default_model"]["model"], "model-one")
        self.assertEqual(config["terms_txt"], ["Acme", "Project X"])
        self.assertEqual(config["user_txt"], ["MyName"])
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

        self.service.config = load_config(Path(self.home))
        view = self.call(self.service.settings_view)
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
        self.assertTrue(self.call(self.service.settings_view)["auto_title"])
        self.assertTrue(self.call(self.service.config_json)["auto_title"])
        # Absent from the payload: default true.
        self.save(settings_payload())
        self.assertTrue(self.config_on_disk()["auto_title"])
        self.save(settings_payload(auto_title=False))
        self.assertIs(self.config_on_disk()["auto_title"], False)
        self.assertIs(self.call(self.service.settings_view)["auto_title"], False)
        self.assertIs(self.call(self.service.config_json)["auto_title"], False)
        self.assertIs(self.service.config["auto_title"], False)
        self.save(settings_payload(auto_title=True))
        self.assertIs(self.config_on_disk()["auto_title"], True)
        self.assertTrue(self.call(self.service.settings_view)["auto_title"])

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
            (settings_payload(provider_payload(url="ftp://localhost/v1")), ErrorCode.INVALID_BASE_URL),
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
        self.assertEqual(self.service.config["providers"], [])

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
        response = self.call(self.service.save_key, {"provider": "other", "key": KEY}, expected=400)
        self.assertEqual(response["error"]["code"], ErrorCode.PROVIDER_NOT_SAVED)
        response = self.call(self.service.save_key, {"provider": "fake", "key": "  " + KEY + "\n"})
        self.assertEqual(response["key"], {"status": "saved", "storage": "keyring"})
        self.assertEqual(self.stored_key(), KEY)
        view = self.call(self.service.settings_view)
        self.assertEqual(view["providers"][0]["key"], {"status": "saved", "storage": "keyring"})
        self.call(self.service.config_json)
        for fragment in (KEY, KEY[-4:], KEY[:8]):
            self.assertNotIn(fragment, self.responses)
            self.assertNotIn(fragment, self.output)
        self.assertNotIn(KEY, json.dumps(self.config_on_disk()))
        with open(os.path.join(self.home, "keys.json"), encoding="utf-8") as handle:
            self.assertNotIn(KEY[:8], handle.read())

    def test_invalid_key_is_not_quoted(self):
        for key in ("with space-secret", "", "x" * 5000, "accent-\u00f1"):
            response = self.call(self.service.save_key, {"provider": "fake", "key": key}, expected=400)
            self.assertNotIn("secret", response["error"]["message"])
        self.assertIsNone(self.stored_key())

    def test_key_is_cleaned_when_copied(self):
        # Inner line breaks, invisible characters, BOM, NBSP and Bearer prefix.
        for pasted in (
            KEY[:10] + "\r\n" + KEY[10:],
            "\ufeff" + KEY + "\u200b",
            "\u00a0" + KEY + "\u00a0",
            "Bearer " + KEY,
            "bearer\t" + KEY + "\n",
        ):
            self.call(self.service.save_key, {"provider": "fake", "key": pasted})
            self.assertEqual(self.stored_key(), KEY)

    def test_invalid_key_says_where_without_quoting_it(self):
        response = self.call(
            self.service.save_key, {"provider": "fake", "key": "abc secret"}, expected=400
        )
        self.assertEqual(response["error"]["code"], ErrorCode.API_KEY_HAS_SPACE)
        self.assertEqual(response["error"]["params"], {"position": 4, "length": 10})
        self.assertIn("position 4 of 10", response["error"]["message"])
        self.assertNotIn("secret", response["error"]["message"])
        response = self.call(
            self.service.save_key, {"provider": "fake", "key": "abc\u00f1secret"}, expected=400
        )
        self.assertEqual(response["error"]["code"], ErrorCode.API_KEY_BAD_CHARACTER)
        self.assertIn("position 4 of 10", response["error"]["message"])
        self.assertNotIn("secret", response["error"]["message"])
        self.assertIsNone(self.stored_key())

    def test_delete_key(self):
        self.call(self.service.save_key, {"provider": "fake", "key": KEY})
        response = self.call(self.service.delete_key, "fake")
        self.assertEqual(response["key"]["status"], "not_configured")
        self.assertIsNone(self.stored_key())
        response = self.call(self.service.delete_key, "fake", expected=404)
        self.assertEqual(response["error"]["code"], ErrorCode.API_KEY_NOT_FOUND)
        self.call(self.service.delete_key, "../config", expected=400)

    def test_environment_variable_is_ignored(self):
        # CODEVEIL_API_KEY_<NAME> is no longer a key source.
        with mock.patch.dict(os.environ, {"CODEVEIL_API_KEY_FAKE": KEY}):
            view = self.call(self.service.settings_view)
            self.assertEqual(view["providers"][0]["key"],
                             {"status": "not_configured", "storage": ""})
            response = self.call(self.service.delete_key, "fake", expected=404)
            self.assertEqual(response["error"]["code"], ErrorCode.API_KEY_NOT_FOUND)
            with self.assertRaises(ProviderError) as caught:
                read_api_key(self.home, "fake")
            self.assertEqual(caught.exception.code, ErrorCode.API_KEY_MISSING)
        self.assertNotIn(KEY, self.responses)

    def test_removing_a_provider_does_not_delete_its_key(self):
        self.call(self.service.save_key, {"provider": "fake", "key": KEY})
        response = self.save(settings_payload())
        self.assertEqual(response["settings"]["orphan_keys"], ["fake"])
        self.assertIsNotNone(self.stored_key())
        self.call(self.service.delete_key, "fake")
        self.assertEqual(self.call(self.service.settings_view)["orphan_keys"], [])


class TestConnectionTest(BaseSettings):
    def prepare(self, mode="ok", delay=0.0, kind="openai", timeout=None):
        fake = FakeProvider(kind=kind, mode=mode, delay=delay)
        self.addCleanup(fake.close)
        extra = {"timeout": timeout} if timeout else {}
        self.save(settings_payload(provider_payload(url=fake.base_url(), kind=kind, **extra),
                                   key_retarget={"fake": "clear"}))
        self.call(self.service.save_key, {"provider": "fake", "key": KEY})
        return fake

    def ping(self):
        return self.call(self.service.test_connection, {"provider": "fake", "model": "model-one"})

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

    def test_uses_the_provider_timeout(self):
        # Slow providers (16-63 s seen) need the whole configured timeout,
        # not a shorter cap for the test.
        self.prepare(timeout=90)
        seen = []
        real_post = settings_key._post

        def spy(target, *args):
            seen.append(target.timeout)
            return real_post(target, *args)

        with mock.patch.object(settings_key, "_post", spy):
            response = self.ping()
        self.assertTrue(response["ok"], response)
        self.assertEqual(seen, [90])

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
        response = self.call(self.service.test_connection, {"provider": "nothing"})
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["code"], ErrorCode.PROVIDER_NOT_SAVED)


class TestReasoningPerModel(BaseSettings):
    """Settings > Providers and models: "Reasoning: display" (hidden, final,
    live) and "Reasoning: effort" (default, low, medium, high)."""

    def with_reasoning(self, display, effort, **extra):
        data = provider_payload(**extra)
        data["models"][0].update(reasoning_display=display, reasoning_effort=effort)
        return data

    def test_save_and_the_ui_sees_the_same_values(self):
        response = self.save(settings_payload(self.with_reasoning("live", "high")))
        self.assertEqual(self.config_on_disk()["providers"][0]["models"][0], {
            "id": "model-one", "name": "Model one",
            "reasoning_display": "live", "reasoning_effort": "high"})
        for model in (response["settings"]["providers"][0]["models"][0],
                      self.call(self.service.config_json)["providers"][0]["models"][0]):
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
        self.call(self.service.save_key, {"provider": "fake", "key": KEY})
        response = self.call(self.service.test_connection, {"provider": "fake", "model": "model-one"})
        self.assertTrue(response["ok"], response)
        body = fake.received[-1]["body"]
        self.assertEqual(body["reasoning_effort"], "medium")
        self.assertNotIn("max_tokens", body)


if __name__ == "__main__":
    unittest.main()


class TestKeyRetarget(BaseSettings):
    def setUp(self):
        super().setUp()
        self.save(settings_payload(
            provider_payload("fake", "https://api.one.example/v1"),
            provider_payload("other", "https://api.two.example/v1"),
        ))
        for name in ("fake", "other"):
            self.call(self.service.save_key, {"provider": name, "key": KEY})

    def resave(self, *providers):
        return self.save(settings_payload(*providers))

    def test_base_url_change_asks_and_writes_nothing(self):
        before = self.config_on_disk()
        response = self.save(settings_payload(
            provider_payload("fake", "https://evil.example/v1"),
            provider_payload("other", "https://api.two.example/v1"),
        ), expected=409)
        self.assertEqual(response["error"]["code"], "api_key_retarget_confirm")
        self.assertEqual(response["error"]["params"], {"names": "fake"})
        self.assertEqual(self.config_on_disk(), before)
        self.assertEqual(self.stored_key("fake"), KEY)

    def test_type_only_change_also_asks(self):
        response = self.save(settings_payload(
            provider_payload("fake", "https://api.one.example", kind="anthropic"),
            provider_payload("other", "https://api.two.example/v1"),
        ), expected=409)
        self.assertEqual(response["error"]["params"], {"names": "fake"})

    def test_keep_writes_config_and_records_the_new_target(self):
        response = self.save(settings_payload(
            provider_payload("fake", "https://new.example/v1"),
            provider_payload("other", "https://api.two.example/v1"),
            key_retarget={"fake": "keep"},
        ))
        self.assertEqual(response["keys_cleared"], [])
        self.assertEqual(self.config_on_disk()["providers"][0]["baseURL"], "https://new.example/v1")
        self.assertEqual(keystore.entry(self.home, "fake")["baseURL"], "https://new.example/v1")
        self.assertEqual(response["settings"]["providers"][0]["key"]["status"], "saved")
        self.assertEqual(self.stored_key("fake"), KEY)

    def test_clear_deletes_the_key_and_reports_it(self):
        response = self.save(settings_payload(
            provider_payload("fake", "https://evil.example/v1"),
            provider_payload("other", "https://api.two.example/v1"),
            key_retarget={"fake": "clear"},
        ))
        self.assertEqual(response["keys_cleared"], ["fake"])
        self.assertIsNone(keystore.entry(self.home, "fake"))
        self.assertIsNotNone(self.stored_key("other"))
        self.assertEqual(response["settings"]["providers"][0]["key"]["status"], "not_configured")

    def test_no_saved_key_no_question(self):
        self.call(self.service.delete_key, "fake")
        response = self.resave(
            provider_payload("fake", "https://evil.example/v1"),
            provider_payload("other", "https://api.two.example/v1"),
        )
        self.assertEqual(response["keys_cleared"], [])

    def test_kept_when_unchanged_or_other_fields_change(self):
        response = self.resave(
            provider_payload("fake", "https://api.one.example/v1/", timeout=30),
            provider_payload("other", "https://api.two.example/v1", max_tokens=100),
        )
        self.assertEqual(response["keys_cleared"], [])
        self.assertIsNotNone(self.stored_key("fake"))
        self.assertIsNotNone(self.stored_key("other"))
        response = self.resave(
            provider_payload("fake", "https://api.one.example/v1"),
            provider_payload("other", "https://api.two.example/v1"),
        )
        self.assertEqual(response["keys_cleared"], [])
