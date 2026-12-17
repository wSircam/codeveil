"""Guided startup: `key_configured` in the configuration view of the
service (without exposing the key). The startup diagnosis itself is in
tests/ui_logic/test_ui_logic_startup.py."""

import unittest

from test_settings import BaseSettings, provider_payload, settings_payload
from test_api import KEY


class TestKeyConfigured(BaseSettings):
    def ui_config(self):
        return self.call(self.service.config_json)

    def test_without_providers(self):
        self.assertEqual(self.ui_config()["providers"], [])

    def test_key_configured_without_exposing_the_key(self):
        self.save(settings_payload(provider_payload("fake"), provider_payload("other")))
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


if __name__ == "__main__":
    unittest.main()
