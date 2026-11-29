"""Python loader of the translations (codeveil/i18n)."""

from __future__ import annotations

import json
import unittest

from codeveil.i18n import Catalog, available_languages, load_language, web_locales_script
from codeveil.i18n.catalog import interpolate, plural_category


class TestLanguages(unittest.TestCase):

    def test_lists_english_first_with_native_names(self):
        languages = available_languages()
        self.assertEqual(languages[0], {"code": "en", "name": "English"})
        self.assertIn({"code": "es", "name": "Espa\u00f1ol"}, languages)

    def test_unknown_or_unsafe_code_falls_back_to_english(self):
        for code in ("xx", "../en", ""):
            self.assertEqual(load_language(code).code, "en", code)

    def test_spanish_loads_with_english_fallback(self):
        spanish = load_language("es")
        self.assertEqual(spanish.code, "es")
        self.assertEqual(spanish.t("common.cancel"), "Cancelar")
        self.assertEqual(load_language("en").t("common.cancel"), "Cancel")


class TestFallback(unittest.TestCase):

    def setUp(self):
        self.catalog = Catalog("xx", "X", {"a": "A"}, {"a": "english a", "b": "english b"})

    def test_active_language_wins(self):
        self.assertEqual(self.catalog.t("a"), "A")

    def test_missing_key_uses_english(self):
        self.assertEqual(self.catalog.t("b"), "english b")
        self.assertFalse(self.catalog.has("b"))
        self.assertTrue(self.catalog.has("a"))

    def test_unknown_key_returns_the_key(self):
        self.assertEqual(self.catalog.t("nope.key"), "nope.key")


class TestPlaceholdersAndPlurals(unittest.TestCase):

    def test_fills_known_placeholders_and_keeps_unknown(self):
        self.assertEqual(interpolate("{a} and {b}", {"a": 1}), "1 and {b}")
        self.assertEqual(interpolate("{a}", {"a": None}), "{a}")
        self.assertEqual(interpolate("plain"), "plain")

    def test_plural_category(self):
        self.assertEqual(plural_category(1), "one")
        self.assertEqual(plural_category(0), "other")
        self.assertEqual(plural_category(5), "other")

    def test_plural_forms_with_other_fallback(self):
        catalog = Catalog("xx", "X", {
            "n.one": "{count} item", "n.other": "{count} items", "m.other": "{count} ms"})
        self.assertEqual(catalog.t("n", {"count": 1}), "1 item")
        self.assertEqual(catalog.t("n", {"count": 3}), "3 items")
        self.assertEqual(catalog.t("m", {"count": 1}), "1 ms")

    def test_count_not_a_number_uses_the_plain_key(self):
        catalog = Catalog("xx", "X", {"k": "v {count}", "k.other": "other"})
        self.assertEqual(catalog.t("k", {"count": "2"}), "v 2")


class TestWebScript(unittest.TestCase):

    def test_registers_every_language_with_json_payload(self):
        script = web_locales_script()
        lines = script.strip().splitlines()
        self.assertEqual(len(lines), len(available_languages()))
        first = lines[0]
        self.assertTrue(first.startswith('registerLocale("en", '))
        payload = json.loads(first[len('registerLocale("en", '):-2])
        self.assertEqual(payload["messages"], load_language("en").messages)


if __name__ == "__main__":
    unittest.main()
