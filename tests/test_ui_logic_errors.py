"""Pure error formatter shared by every front end (codeveil.ui_logic.errors)."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from codeveil.i18n import load_language  # noqa: E402
from codeveil.ui_logic.errors import (  # noqa: E402
    display_text,
    error_display,
    error_text,
    is_retryable,
    label_key,
    localize_label,
    localize_params,
)

EN = load_language("en")
ES = load_language("es")


class TestLabels(unittest.TestCase):

    def test_label_key_is_a_slug(self):
        self.assertEqual(label_key("global timeout"), "global_timeout")
        self.assertEqual(label_key(" baseURL "), "baseurl")
        self.assertEqual(label_key("max_tokens"), "max_tokens")

    def test_known_label_becomes_a_message_and_unknown_stays(self):
        self.assertEqual(localize_label("global timeout"),
                         {"key": "labels.global_timeout", "params": {}})
        self.assertEqual(localize_label("something else"), "something else")

    def test_provider_label_and_parts(self):
        self.assertEqual(localize_label("provider foo"),
                         {"key": "labels.provider", "params": {"name": "foo"}})
        label = localize_label("provider foo, max_tokens")
        self.assertEqual(label["key"], "labels.join")
        self.assertEqual(display_text(EN, label), "provider foo, max_tokens")
        self.assertEqual(display_text(ES, label), ES.t("labels.provider", {"name": "foo"}) + ", max_tokens")
        mixed = localize_label("provider foo, mystery")
        self.assertEqual(display_text(ES, mixed), ES.t("labels.provider", {"name": "foo"}) + ", mystery")

    def test_only_label_params_are_localized_and_reason_code_adds_reason(self):
        params = localize_params({"field": "global timeout", "min": 1, "name": "global timeout",
                                  "reason_code": "chat_archived"})
        self.assertEqual(params["field"], {"key": "labels.global_timeout", "params": {}})
        self.assertEqual(params["name"], "global timeout")
        self.assertEqual(params["min"], 1)
        self.assertEqual(params["reason"], {"key": "errors.chat_archived", "params": {}})
        self.assertNotIn("reason", localize_params({"reason_code": "no_such_code"}))


class TestErrorDisplay(unittest.TestCase):

    def test_no_error(self):
        self.assertIsNone(error_display(None))
        self.assertIsNone(error_display({}))
        self.assertEqual(error_text(EN, None), "")

    def test_provider_error_is_verbatim_after_its_label(self):
        shown = error_display({"code": "provider_error", "message": "Raw {x}", "status": 429})
        self.assertEqual(shown, {"key": "error.provider", "params": {"status": 429},
                                 "verbatim": "Raw {x}"})
        self.assertEqual(error_display({"code": "provider_error", "message": "m",
                                        "params": {"status": 500}})["params"], {"status": 500})
        no_status = error_display({"code": "provider_error", "message": "boom"})
        self.assertEqual(no_status["key"], "error.providerNoStatus")
        self.assertEqual(no_status["verbatim"], "boom")
        self.assertTrue(error_text(ES, {"code": "provider_error", "message": "boom"})
                        .endswith(" boom"))

    def test_details_are_translated_in_spanish(self):
        error = {"code": "setting_out_of_range", "message": "global timeout: out of range",
                 "params": {"field": "global timeout", "min": 1, "max": 3600}}
        self.assertEqual(error_text(EN, error), "global timeout: out of range (1 to 3600).")
        self.assertEqual(error_text(ES, error), ES.t("errors.setting_out_of_range", {
            "field": ES.t("labels.global_timeout"), "min": 1, "max": 3600}))
        self.assertNotEqual(ES.t("labels.global_timeout"), "global timeout")
        models = {"code": "models_required", "message": "x", "params": {"provider": "provider foo"}}
        self.assertEqual(error_text(ES, models), ES.t("errors.models_required", {
            "provider": ES.t("labels.provider", {"name": "foo"})}))

    def test_unknown_or_unfilled_code_shows_the_service_message(self):
        self.assertEqual(error_display({"code": "nope", "message": "server text"}),
                         {"key": "", "params": {}, "verbatim": "server text"})
        self.assertEqual(error_text(ES, {"code": "setting_empty", "message": "service text",
                                         "params": {}}), "service text")
        self.assertEqual(error_display({"code": "nope"}), {"key": "error.unknown", "params": {}})
        self.assertEqual(error_text(EN, {"code": "chat_archived", "message": "x"}),
                         "Archived chat: unarchive it to continue.")

    def test_plain_string_is_kept(self):
        self.assertEqual(error_text(ES, "plain"), "plain")


class TestRetryable(unittest.TestCase):

    def test_leaks_without_force_are_not_retryable(self):
        self.assertFalse(is_retryable({"errors": ["leak"]}, False))
        self.assertTrue(is_retryable({"errors": ["leak"]}, True))
        self.assertTrue(is_retryable({"errors": []}, False))
        self.assertTrue(is_retryable(None, False))


if __name__ == "__main__":
    unittest.main()
