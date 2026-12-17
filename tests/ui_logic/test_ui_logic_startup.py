"""Tests of codeveil.ui_logic.startup (ports of web/startup.js)."""

import unittest

from codeveil.ui_logic import startup
from codeveil.ui_logic.messages import msg


def provider(name, models=1, key=True):
    data = {"name": name, "models": [{"id": "m%d" % i} for i in range(models)]}
    if key is not None:
        data["key_configured"] = key
    return data


class DiagnosisTests(unittest.TestCase):
    # mirrors startupDiagnosis

    def test_without_config_does_not_block(self):
        self.assertTrue(startup.startup_diagnosis(None).ready)

    def test_no_providers(self):
        d = startup.startup_diagnosis({"providers": []})
        self.assertEqual((d.ready, d.kind, d.provider), (False, "no_providers", ""))
        self.assertEqual(d.title, msg("startup.noProvidersTitle"))
        self.assertEqual(d.button, msg("startup.noProvidersButton"))

    def test_no_models_names_first_provider(self):
        d = startup.startup_diagnosis({"providers": [provider("a", 0), provider("b", 0)]})
        self.assertEqual((d.kind, d.provider), ("no_models", "a"))
        self.assertEqual(d.detail, msg("startup.noModelsDetail", provider="a"))

    def test_no_key_for_default_provider(self):
        config = {"providers": [provider("a", key=False), provider("b")],
                  "default_model": {"provider": "a", "model": "m0"}}
        d = startup.startup_diagnosis(config)
        self.assertEqual((d.kind, d.provider), ("no_key", "a"))
        self.assertEqual(d.title, msg("startup.noKeyTitle", provider="a"))

    def test_chosen_model_wins_over_default(self):
        config = {"providers": [provider("a", key=False), provider("b")],
                  "default_model": {"provider": "a", "model": "m0"}}
        d = startup.startup_diagnosis(config, {"provider": "b", "model": "m0"})
        self.assertTrue(d.ready)
        self.assertEqual(d.provider, "b")

    def test_missing_key_configured_is_fine(self):
        d = startup.startup_diagnosis({"providers": [provider("a", key=None)]})
        self.assertTrue(d.ready)

    def test_provider_without_models_falls_to_first_with_models(self):
        # mirrors providerInUse
        config = {"providers": [provider("a", 0), provider("b")],
                  "default_model": {"provider": "a", "model": "x"}}
        self.assertEqual(startup.provider_in_use(config)["name"], "b")

    def test_unknown_default_falls_to_first_with_models(self):
        config = {"providers": [provider("a")], "default_model": {"provider": "zzz"}}
        self.assertEqual(startup.provider_in_use(config)["name"], "a")

    def test_empty_chosen_provider_uses_default(self):
        config = {"providers": [provider("a"), provider("b")],
                  "default_model": {"provider": "b"}}
        self.assertEqual(startup.provider_in_use(config, {"provider": None})["name"], "b")


class TargetTests(unittest.TestCase):
    # mirrors startupSettingsTarget
    def test_targets(self):
        d = startup.startup_diagnosis({"providers": []})
        self.assertEqual(startup.startup_settings_target(d), {"section": "providers", "isNew": True})
        d = startup.startup_diagnosis({"providers": [provider("a", 0)]})
        self.assertEqual(startup.startup_settings_target(d),
                         {"section": "providers", "provider": "a", "key": False})
        d = startup.startup_diagnosis({"providers": [provider("a", key=False)]})
        self.assertEqual(startup.startup_settings_target(d),
                         {"section": "providers", "provider": "a", "key": True})


class ComposeTests(unittest.TestCase):
    def setUp(self):
        self.missing = startup.startup_diagnosis({"providers": []})
        self.ready = startup.startup_diagnosis(None)

    def test_blocked_only_for_draft(self):  # startupBlocked
        self.assertTrue(startup.startup_blocked({"draft": True}, self.missing))
        self.assertFalse(startup.startup_blocked({"draft": False}, self.missing))
        self.assertFalse(startup.startup_blocked(None, self.missing))
        self.assertFalse(startup.startup_blocked({"draft": True}, self.ready))

    def test_placeholder_keys(self):  # applyStartupBox
        self.assertEqual(startup.compose_placeholder_key(True, {"draft": True}),
                         "compose.placeholderBlocked")
        self.assertEqual(startup.compose_placeholder_key(False, {"draft": True}),
                         "compose.placeholderDraft")
        self.assertEqual(startup.compose_placeholder_key(False, {"id": "x"}),
                         "compose.placeholderChat")

    def test_send_buttons(self):  # updateButtons
        self.assertTrue(startup.send_buttons_enabled(None, False, False))
        self.assertFalse(startup.send_buttons_enabled({"status": "archived"}, False, False))
        self.assertFalse(startup.send_buttons_enabled({}, True, False))
        self.assertFalse(startup.send_buttons_enabled({}, False, True))

    def test_announcement_only_changes(self):  # announceStartup
        text, last = startup.startup_announcement(True, self.missing, None)
        self.assertEqual(text, self.missing.title)
        self.assertEqual(startup.startup_announcement(True, self.missing, last), (None, last))
        text, last = startup.startup_announcement(False, self.ready, last)
        self.assertEqual(text, msg("startup.ready"))
        self.assertIsNone(last)
