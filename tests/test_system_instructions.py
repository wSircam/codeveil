"""System instructions (the header sent to the model): a default per UI
language, a user override in CODEVEIL_HOME and the language of the
request."""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from service_base import GOLDEN_INPUT_DOC, FakeProviderService  # noqa: E402

from codeveil.chat.template import default_system_text, load_api_system  # noqa: E402

REQUIRED = ["{{LANGUAGES}}", "{{EXTRA}}", "{{EXAMPLE}}", "{{TAGS}}", "{{FILE_EXAMPLE}}"]


class TestSystemInstructions(FakeProviderService):

    def preview_system(self, language=None):
        data = dict(GOLDEN_INPUT_DOC)
        if language is not None:
            data["language"] = language
        return self.call(self.service.draft_preview, data)["system"]

    def test_default_per_language_has_the_same_placeholders(self):
        english = default_system_text("en")
        spanish = default_system_text("es")
        self.assertNotEqual(english, spanish)
        for gap in REQUIRED:
            self.assertIn(gap, english)
            self.assertIn(gap, spanish)
        self.assertEqual(default_system_text("xx"), english)
        self.assertEqual(default_system_text("../es"), english)
        self.assertNotEqual(load_api_system(language="es"), load_api_system())

    def test_preview_follows_the_request_language(self):
        english = self.preview_system()
        self.assertIn("You are a programming assistant", english)
        self.assertEqual(self.preview_system("en"), english)
        self.assertEqual(self.preview_system("zz"), english)
        spanish = self.preview_system("es")
        self.assertIn("Eres un asistente", spanish)
        self.assertNotIn("{{", spanish)

    def test_view_lists_every_language(self):
        view = self.service.system_instructions_view()
        self.assertEqual(sorted(view)[:2], ["en", "es"])
        self.assertIsNone(view["es"]["custom"])
        self.assertEqual(view["es"]["active"], view["es"]["default"])
        self.assertEqual(view["es"]["default"], default_system_text("es"))

    def test_override_is_saved_used_and_reset(self):
        text = "Custom header for {{LANGUAGES}}. {{EXTRA}}{{EXAMPLE}} {{TAGS}} {{FILE_EXAMPLE}}"
        result = self.call(self.service.save_system_instructions, "es", text)
        self.assertEqual(result, {"ok": True, "missing": []})
        with open(os.path.join(self.home, "config.json"), encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["system_instructions"], {"es": text})
        view = self.service.system_instructions_view()
        self.assertEqual(view["es"]["custom"], text)
        self.assertEqual(view["es"]["active"], text)
        self.assertIsNone(view["en"]["custom"])
        self.assertTrue(self.preview_system("es").startswith("Custom header for"))
        self.assertIn("You are a programming assistant", self.preview_system("en"))
        self.call(self.service.reset_system_instructions, "es")
        with open(os.path.join(self.home, "config.json"), encoding="utf-8") as handle:
            self.assertNotIn("system_instructions", json.load(handle))
        self.assertIn("Eres un asistente", self.preview_system("es"))

    def test_missing_placeholders_warn_but_do_not_block(self):
        result = self.call(self.service.save_system_instructions, "en", "Only {{LANGUAGES}} here")
        self.assertEqual(result["ok"], True)
        self.assertEqual(result["missing"], ["{{EXTRA}}", "{{EXAMPLE}}", "{{TAGS}}", "{{FILE_EXAMPLE}}"])
        self.assertEqual(self.service.system_instructions_view()["en"]["missing"], result["missing"])
        self.assertIn("Only", self.preview_system("en"))

    def test_blank_text_resets_and_unknown_language_is_rejected(self):
        self.call(self.service.save_system_instructions, "en", "x {{LANGUAGES}}")
        self.call(self.service.save_system_instructions, "en", "   \n")
        self.assertIsNone(self.service.system_instructions_view()["en"]["custom"])
        self.call(self.service.save_system_instructions, "../x", "text", expected=400)
        self.call(self.service.reset_system_instructions, "zz", expected=400)


if __name__ == "__main__":
    unittest.main()
