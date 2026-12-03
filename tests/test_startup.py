"""Guided startup: `key_configured` in the configuration view of the
service (without exposing the key). The startup diagnosis itself is in
tests/test_ui_logic_startup.py."""

import os
import unittest
from unittest import mock

from test_settings import BaseSettings, provider_payload, settings_payload
from test_api import KEY


class TestKeyConfigured(BaseSettings):
    def ui_config(self):
        return self.call(self.service.config_json)

    def test_without_providers(self):
        self.assertEqual(self.ui_config()["providers"], [])

    def test_key_configured_without_exposing_the_key(self):
        self.save(settings_payload(provider_payload("fake"), provider_payload("other")))
        with mock.patch.dict(os.environ, {}, clear=False):
            for name in ("FAKE", "OTHER"):
                os.environ.pop("CODEVEIL_API_KEY_" + name, None)
            data = {p["name"]: p for p in self.ui_config()["providers"]}
            self.assertIs(data["fake"]["key_configured"], False)
            self.assertIs(data["other"]["key_configured"], False)
            self.call(self.service.save_key, {"provider": "fake", "key": KEY})
            data = {p["name"]: p for p in self.ui_config()["providers"]}
            self.assertIs(data["fake"]["key_configured"], True)
            self.assertIs(data["other"]["key_configured"], False)
            # Only a boolean: no part of the key comes out.
            for fragment in (KEY, KEY[-4:], KEY[:8]):
                self.assertNotIn(fragment, self.responses)
            self.call(self.service.delete_key, "fake")
            self.assertIs(self.ui_config()["providers"][0]["key_configured"], False)

    def test_key_from_environment_variable(self):
        self.save(settings_payload(provider_payload("fake")))
        with mock.patch.dict(os.environ, {"CODEVEIL_API_KEY_FAKE": KEY}):
            self.assertIs(self.ui_config()["providers"][0]["key_configured"], True)
            self.assertNotIn(KEY, self.responses)


if __name__ == "__main__":
    unittest.main()
