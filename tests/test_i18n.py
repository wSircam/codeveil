"""UI translations (web/i18n/): dictionaries, keys used by the page and
error codes. Pure Python: the dictionaries are parsed with
tests/i18n_dicts.py, no node needed."""

from __future__ import annotations

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from i18n_dicts import (  # noqa: E402
    PLURAL_SUFFIXES, has_key, load_locale, locale_codes, parse_locale, placeholders,
)

from codeveil.config import REASONING_DISPLAY, REASONING_EFFORT  # noqa: E402
from codeveil.errors import ALL_CODES  # noqa: E402
from codeveil.provider import TYPES  # noqa: E402
from codeveil.server import LOCALE_FILES, STATIC_FILES, WEB_DIR  # noqa: E402


def read_web(name: str) -> str:
    with open(os.path.join(str(WEB_DIR), name), encoding="utf-8") as handle:
        return handle.read()


def page_js_files() -> list:
    """Every page script except the dictionaries."""
    return sorted(
        name for name in STATIC_FILES
        if name.endswith(".js") and name not in LOCALE_FILES
    )


def literal_t_keys() -> dict:
    """{key: file} of every t("literal") call in the page scripts."""
    keys = {}
    for name in page_js_files():
        for match in re.finditer(r'\bt\(\s*"([^"]+)"\s*[,)]', read_web(name)):
            keys.setdefault(match.group(1), name)
    return keys


class TestDictionaryFormat(unittest.TestCase):

    def test_parser_reads_a_minimal_file(self):
        parsed = parse_locale(
            'registerLocale("xx", {\n  name: "X\\u00e9",\n'
            '  messages: {\n    "a.b": "c {d}"\n  }\n});\n')
        self.assertEqual(parsed["code"], "xx")
        self.assertEqual(parsed["name"], "X\u00e9")
        self.assertEqual(parsed["messages"], {"a.b": "c {d}"})

    def test_every_published_dictionary_parses_with_its_code(self):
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

    def test_provider_error_keeps_the_message_verbatim(self):
        i18n = read_web("i18n/i18n.js")
        body = i18n[i18n.index("function errorMessage"):]
        body = body[:body.index("\n}\n")]
        self.assertIn('error.code === "provider_error"', body)
        self.assertIn('label + " " + (error.message || "")', body)
        self.assertIn("error.message || t(", body)


class TestKeysUsedByThePage(unittest.TestCase):

    def setUp(self):
        self.english = load_locale("en")["messages"]

    def test_data_i18n_keys_exist(self):
        html = read_web("index.html")
        used = re.findall(r'data-i18n(?:-title|-placeholder|-aria-label)?="([^"]+)"', html)
        self.assertGreater(len(used), 100)
        missing = sorted({key for key in used if not has_key(self.english, key)})
        self.assertEqual(missing, [])

    def test_literal_t_keys_exist(self):
        keys = literal_t_keys()
        self.assertGreater(len(keys), 200)
        missing = sorted(k for k in keys if not has_key(self.english, k))
        self.assertEqual(missing, [])

    def test_key_tables_in_scripts_exist(self):
        """Keys written as plain strings (tables of steps or options)."""
        namespaces = {key.split(".", 1)[0] for key in self.english}
        missing = []
        for name in page_js_files():
            for match in re.finditer(r'"([a-zA-Z]+)\.([A-Za-z0-9_.]*[A-Za-z0-9_])"', read_web(name)):
                if match.group(1) in namespaces:
                    key = match.group(1) + "." + match.group(2)
                    if not has_key(self.english, key):
                        missing.append((name, key))
        self.assertEqual(missing, [])

    def test_dynamic_keys_cover_the_wire_values(self):
        for value in ("api", "folder"):
            self.assertIn("chat.mode." + value, self.english)
        for value in ("active", "archived"):
            self.assertIn("chat.status." + value, self.english)
        for value in ("file", "env", "not_configured"):
            self.assertIn("settings.key.status." + value, self.english)
        for value in TYPES:
            self.assertIn("settings.provider.help." + value, self.english)
        for value in REASONING_EFFORT:
            self.assertIn("settings.model.effort." + value, self.english)
        providers = read_web("settings_providers.js")
        for value in REASONING_DISPLAY + REASONING_EFFORT:
            self.assertIn('["%s", "settings.model.' % value, providers)


class TestPageWiring(unittest.TestCase):

    def test_scripts_load_i18n_first(self):
        html = read_web("index.html")
        order = [html.index('src="/static/%s"' % name)
                 for name in ("i18n/i18n.js",) + LOCALE_FILES + ("core.js", "app.js")]
        self.assertEqual(order, sorted(order))

    def test_every_dictionary_is_published_and_loaded(self):
        html = read_web("index.html")
        for name in LOCALE_FILES:
            self.assertIn(name, STATIC_FILES)
            self.assertIn('<script src="/static/%s"></script>' % name, html)
        self.assertEqual(sorted(os.listdir(os.path.join(str(WEB_DIR), "i18n"))),
                         sorted(["i18n.js"] + [os.path.basename(n) for n in LOCALE_FILES]))

    def test_default_language_is_english(self):
        i18n = read_web("i18n/i18n.js")
        self.assertIn('var DEFAULT_LOCALE = "en";', i18n)
        self.assertIn('<html lang="en">', read_web("index.html"))
        self.assertIn("document.documentElement.lang = getLocale();", i18n)

    def test_language_selector_in_settings(self):
        self.assertIn('id="st-language"', read_web("index.html"))
        self.assertIn("setLocale(selector.value)", read_web("settings.js"))


# Distinctive Spanish words; none may appear outside the Spanish dictionary.
SPANISH_WORDS = re.compile(
    r"\b(que|para|los|las|del|una|esta|sin|desde|hasta|nuevo|nueva|guardar|borrar|"
    r"quitar|enviar|revisar|ajustes|mensaje|archivo|carpeta|proveedor|modelo|"
    r"fragmento|turno|estado|pulsa|escribe|chequeo|recrear|razonamiento)\b",
    re.I,
)


class TestEnglishOnlyOutsideSpanish(unittest.TestCase):

    def test_no_spanish_in_web_files(self):
        offenders = []
        for root, _, files in os.walk(str(WEB_DIR)):
            for name in files:
                path = os.path.join(root, name)
                if os.path.relpath(path, str(WEB_DIR)).replace("\\", "/") == "i18n/es.js":
                    continue
                with open(path, encoding="utf-8") as handle:
                    for number, line in enumerate(handle, 1):
                        match = SPANISH_WORDS.search(line)
                        if match:
                            offenders.append("%s:%d %s" % (name, number, match.group(0)))
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
