"""Name autocomplete in the message box (ui_logic.autocomplete)."""

from __future__ import annotations

import unittest

from codeveil.languages import all_languages, by_id
from codeveil.ui_logic.autocomplete import (
    names_in_code, normalize, query_starts, suggest, word_starts)

CODE = (
    "package com.shop.desk\n\n"
    "class ServiceDeskAPI(private val client: HttpClient) {\n"
    "    val cacheSize = 10\n"
    "    fun retrieveDeskInfo(id: String): DeskInfo = client.get(id)\n"
    "}\n"
)
NAMES = ["ServiceDeskAPI", "client", "cacheSize", "retrieveDeskInfo", "DeskInfo"]


def at_end(text, names=NAMES):
    return suggest(text, len(text), names)


class TestRules(unittest.TestCase):
    def test_normalize_and_word_starts(self):
        self.assertEqual(normalize("Retrieve desk_info-x"), "retrievedeskinfox")
        self.assertEqual(word_starts("retrieveDeskInfo"), "rdi")
        self.assertEqual(word_starts("SHOP_ITEM_ID"), "sii")
        self.assertEqual(word_starts("ServiceDeskAPI"), "sda")

    def test_query_starts_take_up_to_four_words(self):
        text = "one two three four five"
        self.assertEqual(query_starts(text, len(text)), [4, 8, 14, 19])
        self.assertEqual(query_starts("fix it ", 7), [])  # after a space
        self.assertEqual(query_starts("fixit", 2), [])  # inside a word
        self.assertEqual(query_starts("a.b", 3), [2])  # a dot breaks the words


class TestSuggest(unittest.TestCase):
    def test_spaced_words_complete_to_the_name(self):
        self.assertEqual(at_end("please fix retrieve desk info"),
                         {"start": 11, "items": ["retrieveDeskInfo"]})

    def test_joined_and_cased_words(self):
        self.assertEqual(at_end("why RetrieveDesk")["items"], ["retrieveDeskInfo"])
        self.assertEqual(at_end("see service_desk")["items"], ["ServiceDeskAPI"])

    def test_word_starts(self):
        self.assertEqual(at_end("check rdi")["items"], ["retrieveDeskInfo"])

    def test_prefix_ranks_before_subsequence_and_keeps_the_given_order(self):
        names = ["deskManager", "DeskInfo", "dataKeeper"]
        self.assertEqual(at_end("desk", names)["items"], ["deskManager", "DeskInfo"])
        self.assertEqual(at_end("dkpr", names)["items"], ["dataKeeper"])

    def test_short_or_unrelated_queries_open_nothing(self):
        for text in ("re", "the cat", "", "fix retrieveDeskInfo", "zzzz"):
            with self.subTest(text):
                self.assertEqual(at_end(text)["items"], [])
        # A word inside the text does not match by subsequence (other first letter).
        self.assertEqual(at_end("info")["items"], [])

    def test_limit_and_short_names(self):
        names = ["item%d" % n for n in range(10)] + ["it"]
        found = at_end("item", names)["items"]
        self.assertEqual(len(found), 6)
        self.assertNotIn("it", found)


class TestNamesInCode(unittest.TestCase):
    def test_declarations_and_properties_without_packages(self):
        found = names_in_code(CODE)
        for name in ("ServiceDeskAPI", "client", "cacheSize", "retrieveDeskInfo"):
            self.assertIn(name, found)
        for absent in ("com", "shop", "desk", "package"):
            self.assertNotIn(absent, found)

    def test_function_parameters(self):
        kotlin = (
            "fun launch(\n    activity: AppCompatActivity,\n    clearTop: Boolean,\n"
            "    targetTab: String = \"\",\n) {\n"
            "    val intent = Intent(activity, Screen::class.java)\n"
            "    intent.putExtra(EXTRA_TAB, targetTab)\n}\n")
        found = names_in_code(kotlin)
        for name in ("activity", "clearTop", "targetTab"):
            self.assertIn(name, found)
        self.assertEqual(at_end("pass clea", found)["items"], ["clearTop"])
        java = "void launch(Activity activity, boolean clearTop, List<String> tabs) { show(first, second); }"
        found = names_in_code(java)
        for name in ("activity", "clearTop", "tabs"):
            self.assertIn(name, found)
        # Call arguments and :: references are not parameters.
        for absent in ("first", "second"):
            self.assertNotIn(absent, found)
        self.assertNotIn("println", names_in_code("fun f() { list.forEach(::println) }"))

    def test_swift_declarations_and_parameters(self):
        swift = (
            "import Foundation\nclass Launcher {\n  let router: Router\n"
            "  func launch(from screen: Screen, _ animated: Bool, clearTop: Bool = false) {\n"
            "    let target = screen.next\n  }\n}\n")
        found = names_in_code(swift, by_id("swift"))
        for name in ("Launcher", "router", "launch", "screen", "animated", "clearTop", "target"):
            self.assertIn(name, found)
        self.assertNotIn("Foundation", found)

    def test_every_code_language_feeds_the_autocomplete(self):
        # Any registered language except markup suggests names through its
        # own lexer, so a new language needs no change in autocomplete.
        code = "class Launcher {\n  fun launch(clearTop: Boolean) {}\n}\n"
        for language in all_languages():
            with self.subTest(language.id):
                found = names_in_code(code, language)
                if language.suggests_names:
                    self.assertIn("Launcher", found)
                    self.assertIn("clearTop", found)
        self.assertFalse(by_id("xml").suggests_names)

    def test_bad_input_never_raises(self):
        self.assertEqual(names_in_code(""), [])
        names_in_code('class "unterminated')


class TestChatNames(unittest.TestCase):
    def test_map_names_newest_first_without_packages_and_new_names(self):
        from codeveil.chat.views import code_names
        from codeveil.core.mapping import Mapping

        mapping = Mapping()
        mapping.ensure_symbol("ShopRepository", "Cls")
        mapping.ensure_symbol("shop", "pkg")
        mapping.ensure_symbol("loadItems", "fn")
        mapping.ensure_symbol("NEW_cache", "prop")
        self.assertEqual(code_names(mapping), ["loadItems", "ShopRepository"])


if __name__ == "__main__":
    unittest.main()
