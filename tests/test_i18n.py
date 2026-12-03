"""UI translations (codeveil/i18n/*.json): dictionaries, keys used by the
desktop app and the UI rules, and error codes. Pure Python: the
dictionaries are read with tests/i18n_dicts.py."""

from __future__ import annotations

import glob
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from i18n_dicts import (  # noqa: E402
    PLURAL_SUFFIXES, has_key, load_locale, locale_codes, placeholders,
)

from codeveil.configuration.config import REASONING_EFFORT  # noqa: E402
from codeveil.errors import ALL_CODES  # noqa: E402
from codeveil.providers.client import TYPES  # noqa: E402
from codeveil.i18n import I18N_DIR  # noqa: E402

PACKAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "codeveil")
QML_FILES = sorted(glob.glob(os.path.join(PACKAGE, "desktop", "qml", "**", "*.qml"), recursive=True))
UI_LOGIC_FILES = sorted(glob.glob(os.path.join(PACKAGE, "ui_logic", "*.py")))


def read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def literal_keys(pattern: str, paths) -> dict:
    """{key: file} of every literal key matched by pattern in the files."""
    keys = {}
    for path in paths:
        for match in re.finditer(pattern, read(path)):
            keys.setdefault(match.group(1), os.path.basename(path))
    return keys


class TestDictionaryFormat(unittest.TestCase):

    def test_every_dictionary_loads_with_its_code(self):
        self.assertEqual(locale_codes()[0], "en")
        for code in locale_codes():
            locale = load_locale(code)
            self.assertEqual(locale["code"], code)
            self.assertTrue(locale["name"])
            self.assertGreater(len(locale["messages"]), 100)

    def test_keys_are_english_and_namespaced(self):
        for key in load_locale("en")["messages"]:
            self.assertRegex(key, r"^[a-zA-Z]+(\.[A-Za-z0-9_]+)+$")

    def test_values_are_non_empty_text(self):
        for code in locale_codes():
            for key, value in load_locale(code)["messages"].items():
                self.assertIsInstance(value, str, (code, key))
                self.assertTrue(value.strip(), (code, key))


class TestDictionariesMatch(unittest.TestCase):

    def setUp(self):
        self.english = load_locale("en")["messages"]

    def test_same_keys_in_every_language(self):
        for code in locale_codes():
            messages = load_locale(code)["messages"]
            self.assertEqual(sorted(set(self.english) - set(messages)), [], code + ": missing")
            self.assertEqual(sorted(set(messages) - set(self.english)), [], code + ": extra")

    def test_same_placeholders_in_every_language(self):
        for code in locale_codes():
            messages = load_locale(code)["messages"]
            for key, text in self.english.items():
                self.assertEqual(
                    placeholders(messages[key]), placeholders(text), "%s %s" % (code, key))

    def test_plural_forms_have_other(self):
        for key in self.english:
            if key.endswith(PLURAL_SUFFIXES):
                base = key.rsplit(".", 1)[0]
                self.assertIn(base + ".other", self.english, key)


class TestErrorCodes(unittest.TestCase):

    def test_every_error_code_is_translated(self):
        for code in locale_codes():
            messages = load_locale(code)["messages"]
            missing = [c for c in ALL_CODES if "errors." + c not in messages]
            self.assertEqual(missing, [], code)

    def test_no_entries_for_unknown_codes(self):
        known = {"errors." + c for c in ALL_CODES}
        extra = [k for k in load_locale("en")["messages"]
                 if k.startswith("errors.") and k not in known]
        self.assertEqual(extra, [])


class TestKeysUsed(unittest.TestCase):

    def setUp(self):
        self.english = load_locale("en")["messages"]

    def test_qml_keys_exist(self):
        keys = literal_keys(r'\b[Ii]18n\.tr\(\s*"([^"]+)"\s*[,)]', QML_FILES)
        self.assertTrue(keys)
        missing = sorted(k for k in keys if not has_key(self.english, k))
        self.assertEqual(missing, [])

    def test_ui_logic_message_keys_exist(self):
        keys = literal_keys(r'\bmsg\(\s*"([^"]+)"\s*[,)]', UI_LOGIC_FILES)
        self.assertGreater(len(keys), 50)
        missing = sorted(k for k in keys if not has_key(self.english, k))
        self.assertEqual(missing, [])

    def test_dynamic_keys_cover_the_wire_values(self):
        for value in ("active", "archived"):
            self.assertIn("chat.status." + value, self.english)
        for value in ("saved", "not_configured", "unreadable", "target_changed"):
            self.assertIn("settings.key.status." + value, self.english)
        for value in ("keyring", "file"):
            self.assertIn("settings.key.storage." + value, self.english)
        for value in TYPES:
            self.assertIn("settings.provider.help." + value, self.english)
        for value in REASONING_EFFORT:
            self.assertIn("settings.model.effort." + value, self.english)

    def test_dictionaries_live_in_the_i18n_package(self):
        self.assertTrue(os.path.isfile(os.path.join(str(I18N_DIR), "en.json")))


# Distinctive Spanish words; none may appear in the QML files (the Spanish dictionary is JSON elsewhere).
SPANISH_WORDS = re.compile(
    r"\b(que|para|los|las|del|una|esta|sin|desde|hasta|nuevo|nueva|guardar|borrar|"
    r"quitar|enviar|revisar|ajustes|mensaje|archivo|carpeta|proveedor|modelo|"
    r"fragmento|turno|estado|pulsa|escribe|chequeo|recrear|razonamiento)\b",
    re.I,
)


class TestEnglishOnlyOutsideSpanish(unittest.TestCase):

    def test_no_spanish_in_qml_files(self):
        offenders = []
        for path in QML_FILES:
            for number, line in enumerate(read(path).splitlines(), 1):
                match = SPANISH_WORDS.search(line)
                if match:
                    offenders.append("%s:%d %s" % (os.path.basename(path), number, match.group(0)))
        self.assertTrue(QML_FILES)
        self.assertEqual(offenders, [])


class TestLanguageKeys(unittest.TestCase):
    """Display names and header lines declared by the language modules
    exist in every language file."""

    def test_languages_variants_and_extra_lines_are_translated(self):
        from codeveil import languages

        wanted = {"variant.generic", "language.withVariant"}
        for language in languages.all_languages():
            wanted.add(language.name_key)
            wanted.update(language.prompt_extra_keys)
            for variant in language.variants:
                wanted.add(languages.variant_name_key(language, variant))
                wanted.update(variant.prompt_extra_keys)
        self.assertIn("variant.xml.android", wanted)
        self.assertIn("prompt.extra.androidResources", wanted)
        for code in locale_codes():
            messages = load_locale(code)["messages"]
            self.assertEqual(sorted(key for key in wanted if key not in messages), [], code)


if __name__ == "__main__":
    unittest.main()
