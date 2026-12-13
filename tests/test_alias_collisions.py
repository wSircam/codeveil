"""Alias collisions and ambiguous restoration (synthetic names only).

A real name can have the shape of an alias (a class Cls1, a constant
STR_1, a word URL_1 typed in a message), and one alias can look like
another (fn1 inside fn10). Every case must keep a one-to-one map: what
goes out is restored to exactly what the human wrote, and restore never
turns the human's own word into something else.
"""

from __future__ import annotations

import unittest

from codeveil import languages
from codeveil.core.mapping import Mapping
from codeveil.core.obfuscate import Block, InputDoc, obfuscate
from codeveil.core.report import check_roundtrip
from codeveil.core.restore import restore_code, restore_prose
from codeveil.core.textproc import Options

KOTLIN = languages.by_id("kotlin")


def send(code, prompt="", mapping=None, terms=(), options=None, filename="A.kt"):
    result = obfuscate(InputDoc(prompt, [Block(filename, code)], list(terms)),
                       options or Options(), mapping=mapping)
    sent = result.doc.blocks[0].code
    assert check_roundtrip(code, sent, result.mapping, KOTLIN) is None
    return result, sent


def aliases(mapping):
    return {name: entry["alias"] for name, entry in mapping.symbols.items()}


class TestRealNamesWithAliasShape(unittest.TestCase):
    def test_real_names_get_other_aliases(self):
        code = "class Cls1 { fun fn1(prop1: Int) = prop1 }\nclass Zorb { fun go() = Cls1().fn1(2) }"
        result, sent = send(code)
        self.assertEqual(aliases(result.mapping)["Cls1"], "Cls2")
        self.assertEqual(aliases(result.mapping)["fn1"], "fn2")
        self.assertNotIn("fn1", sent)

    def test_the_prompt_uses_the_alias_of_such_a_real_name(self):
        code = "class Cls1 { fun fn1(prop1: Int) = prop1 }"
        result, _ = send(code, prompt="why does `fn1` fail? and fn1 too")
        self.assertEqual(result.doc.prompt, "why does `fn2` fail? and fn2 too")
        self.assertEqual(result.report.errors, [])
        self.assertEqual(restore_prose(result.doc.prompt, result.mapping).text,
                         "why does `fn1` fail? and fn1 too")

    def test_a_quoted_alias_travels_as_it_is(self):
        result, _ = send("class Wallet { fun pay() = 1 }")
        again, _ = send("class Wallet { fun pay() = 1 }",
                        prompt="you suggested fn1; pay should log", mapping=result.mapping)
        self.assertEqual(again.doc.prompt, "you suggested fn1; pay should log")
        self.assertEqual(again.report.errors, [])

    def test_a_real_name_equal_to_an_alias_in_use_is_reported(self):
        first, _ = send("class Billing { fun charge() = 1 }")
        self.assertEqual(aliases(first.mapping)["charge"], "fn1")
        second, sent = send("class Later { fun fn1() = Billing().charge() }",
                            prompt="is `fn1` right?", mapping=first.mapping)
        self.assertEqual(sent, "class Cls2 { fun fn2() = Cls1().fn1() }")
        # In code both are unambiguous; in the message fn1 could be either,
        # so it stays and the leak scan blocks the send.
        self.assertEqual(second.doc.prompt, "is `fn1` right?")
        self.assertTrue(second.report.errors)
        self.assertEqual(restore_code("fn1() + fn2()", second.mapping, KOTLIN).text,
                         "charge() + fn1()")

    def test_a_constant_named_like_a_string_alias(self):
        result, sent = send('object Keys { const val STR_1 = "zorblax-value" }')
        self.assertNotIn("zorblax", sent)
        self.assertNotIn("STR_1", result.mapping.strings)
        self.assertEqual(restore_code(sent, result.mapping, KOTLIN).text,
                         'object Keys { const val STR_1 = "zorblax-value" }')


class TestWordsTypedInTheMessage(unittest.TestCase):
    def test_a_word_like_a_network_marker_is_not_reused(self):
        result, _ = send("class Net { fun get() = 1 }",
                         prompt="URL_1 points to https://zorblax.example.test/api")
        self.assertEqual(result.doc.prompt, "URL_1 points to URL_2")
        self.assertEqual(restore_prose("URL_1 and URL_2", result.mapping).text,
                         "URL_1 and https://zorblax.example.test/api")

    def test_the_reservation_survives_the_next_turns(self):
        first, _ = send("class Net { fun get() = 1 }", prompt="what does IP_1 mean?")
        saved = Mapping.from_json(first.mapping.to_json())
        self.assertIn("IP_1", saved.reserved)
        second, _ = send("class Net { fun get() = 1 }", prompt="call 10.1.2.3",
                         mapping=saved)
        self.assertEqual(second.doc.prompt, "call IP_2")

    def test_a_term_alias_in_any_case(self):
        result, _ = send("class Zorb { fun go() = 1 }", prompt="the flag term_1 is odd",
                         terms=["zorblax"])
        self.assertEqual(result.mapping.terms, {"zorblax": "TERM_2"})
        self.assertEqual(restore_prose("term_1 and TERM_2", result.mapping).text,
                         "term_1 and zorblax")

    def test_a_kept_name_like_a_term_alias(self):
        options = Options(extra_keep=frozenset({"term_1"}))
        result, _ = send("class Zorb { val term_1 = 3 }", terms=["zorblax"], options=options)
        self.assertEqual(result.mapping.terms, {"zorblax": "TERM_2"})
        self.assertEqual(restore_code("val x = term_1", result.mapping, KOTLIN).text,
                         "val x = term_1")


class TestLookAlikeAliases(unittest.TestCase):
    def setUp(self):
        self.mapping = Mapping()
        for number in range(1, 12):
            self.mapping.ensure_symbol("zorb%d" % number, "fn")

    def test_longer_numbers_are_other_aliases(self):
        result = restore_code("fn10() + fn1() + fn11", self.mapping, KOTLIN)
        self.assertEqual(result.text, "zorb10() + zorb1() + zorb11")

    def test_a_glued_alias_is_only_suggested(self):
        result = restore_code("fn1Async()", self.mapping, KOTLIN)
        self.assertEqual(result.text, "fn1Async()")
        self.assertEqual(result.suspicious[0]["suggestion"], "zorb1Async")

    def test_names_that_differ_only_in_case(self):
        result, sent = send("class Order { val order = Order()\n fun ORDER() = order }")
        self.assertEqual(len(set(aliases(result.mapping).values())), 3)
        self.assertEqual(restore_code(sent, result.mapping, KOTLIN).text,
                         "class Order { val order = Order()\n fun ORDER() = order }")


if __name__ == "__main__":
    unittest.main()
