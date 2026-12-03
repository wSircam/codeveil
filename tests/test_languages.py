"""Tests for the per-language abstraction and for Swift end to end.

Fictional domains: a library and a pet shop.
"""

from __future__ import annotations

import os
import re
import tempfile
import unittest

from codeveil import languages
from codeveil.core.allowlist import Allowlist
from codeveil.chat.api import preview_turn_api
from codeveil.chat.turns import Fragment
from codeveil.chat.chats import ChatError, ChatStore
from codeveil.core.checks import check_allowlist
from codeveil.core.obfuscate import Block, InputDoc, obfuscate
from codeveil.core.report import check_roundtrip
from codeveil.chat.response import restore_response
from codeveil.service import CodeveilService
from codeveil.core.textproc import Options

FIXTURES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
# Names declared in Swift (types, functions, properties and cases).
DECLARED_RE = re.compile(
    r"\b(?:class|struct|enum|protocol|typealias|func|let|var|case)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
SWIFT_KEYWORDS = ("func", "let", "var", "struct", "protocol", "guard", "extension", "init")


def _fixture(name: str) -> str:
    with open(os.path.join(FIXTURES_DIR, name), encoding="utf-8") as handle:
        return handle.read()


def _swift_fixtures() -> list:
    return sorted(n for n in os.listdir(FIXTURES_DIR) if n.endswith(".swift"))


def _obfuscate(blocks, prompt=""):
    return obfuscate(InputDoc(prompt=prompt, blocks=blocks), Options())


class Registry(unittest.TestCase):
    def test_by_extension(self):
        self.assertEqual(languages.by_filename("A.kt").id, "kotlin")
        self.assertEqual(languages.by_filename("build.KTS").id, "kotlin")
        self.assertEqual(languages.by_filename("Book.swift").id, "swift")
        # There is no default language: a name without an extension has none.
        self.assertIsNone(languages.by_filename("NoExtension"))
        self.assertIsNone(languages.by_filename("script.py"))
        self.assertIsNone(languages.by_filename("View.m"))

    def test_for_config(self):
        config = languages.for_config()
        self.assertIn({"id": "kotlin", "extensions": [".kt", ".kts"]}, config)
        self.assertIn({"id": "swift", "extensions": [".swift"]}, config)

    def test_service_config_delivers_languages(self):
        with tempfile.TemporaryDirectory() as home:
            data = CodeveilService(home, {}).config_json()
        self.assertEqual(data["languages"], languages.for_config())

    def test_valid_lists(self):
        self.assertEqual(check_allowlist(), [])

    def test_kotlin_log_and_big(self):
        base = Allowlist.load_default(active_units=("kotlin",))
        self.assertEqual(base.category_of("Log"), "android")
        self.assertEqual(base.category_of("BigDecimal"), "kotlin")
        self.assertEqual(base.category_of("BigInteger"), "kotlin")

    def test_allowlist_per_language(self):
        base = Allowlist.load_default(active_units=("kotlin",))
        self.assertFalse(base.keeps("guard"))
        swift = base.with_units(("swift",))
        self.assertTrue(swift.keeps("guard"))
        self.assertTrue(swift.keeps("URLSession"))
        self.assertEqual(swift.category_of("UIViewController"), "apple")
        self.assertFalse(swift.keeps("ViewModel"))
        self.assertFalse(swift.keeps("Intent"))


class SwiftObfuscation(unittest.TestCase):
    def test_problem_example(self):
        code = '@objc func validateIsbn(_ isbn: String) -> Bool { let url = "https://x.com/a" }'
        result = _obfuscate([Block("Validator.swift", code)])
        self.assertEqual(
            result.doc.blocks[0].code,
            '@objc func fn1(_ prop1: String) -> Bool { let url = "STR_1" }',
        )
        self.assertEqual(result.report.errors, [])

    def test_fixtures_roundtrip_and_keywords(self):
        for name in _swift_fixtures():
            with self.subTest(fixture=name):
                code = _fixture(name)
                result = _obfuscate([Block(name, code)])
                output = result.doc.blocks[0].code
                failure = check_roundtrip(
                    code, output, result.mapping, languages.by_id("swift")
                )
                self.assertIsNone(failure)
                self.assertEqual(result.report.errors, [])
                for keyword in SWIFT_KEYWORDS:
                    if re.search(r"\b%s\b" % keyword, code):
                        self.assertRegex(output, r"\b%s\b" % keyword)

    def test_no_disallowed_declared_name_in_the_output(self):
        allow = Allowlist.load_default(active_units=("swift",))
        for name in _swift_fixtures():
            code = _fixture(name)
            result = _obfuscate([Block(name, code)])
            output = result.doc.blocks[0].code
            declared = set(DECLARED_RE.findall(code))
            self.assertGreater(len(declared), 5)
            for declared_name in sorted(declared):
                if allow.keeps(declared_name):
                    continue
                with self.subTest(fixture=name, alias=result.mapping.alias_of(declared_name)):
                    self.assertNotRegex(output, r"\b%s\b" % re.escape(declared_name))

    def test_module_imports(self):
        code = "import Foundation\nimport UIKit\nimport LibraryKit\nimport struct Shelves.Shelf\n"
        output = _obfuscate([Block("A.swift", code)]).doc.blocks[0].code
        self.assertEqual(
            output,
            "import Foundation\nimport UIKit\nimport pkg1\nimport struct pkg2.Cls1\n",
        )

    def test_interpolation_is_replaced_whole(self):
        result = _obfuscate([Block("A.swift", 'let greeting = "Hello \\(readerName)"')])
        self.assertEqual(result.doc.blocks[0].code, 'let prop1 = "STR_1"')
        self.assertEqual(result.report.strings_interpolated, 1)
        self.assertIn(
            "warning: strings with interpolation replaced whole",
            result.report.warnings,
        )

    def test_string_without_letters_is_kept(self):
        code = 'let divider = ", "\nlet raw = #"-"#'
        output = _obfuscate([Block("A.swift", code)]).doc.blocks[0].code
        self.assertEqual(output, 'let prop1 = ", "\nlet prop2 = #"-"#')

    def test_comments(self):
        code = "/* a /* b */ */\nstruct Book {}\nlet x = 1 // note\n//@ai review Book"
        output = _obfuscate([Block("A.swift", code)]).doc.blocks[0].code
        self.assertEqual(output, "struct Cls1 {}\nlet x = 1\n//@ai review Cls1")

    def test_kotlin_is_not_kept_in_swift(self):
        output = _obfuscate([Block("A.swift", "let intent = Intent()")]).doc.blocks[0].code
        self.assertNotIn("Intent", output)


class Mixed(unittest.TestCase):
    KOTLIN = "class BookRepository(val api: BookApi) {\n    fun searchBook(): Book = api.book()\n}"
    SWIFT = "struct Book {\n    let bookTitle: String\n}\nfunc searchBook() -> Book? { nil }"

    def test_shared_map(self):
        result = _obfuscate(
            [Block("BookRepository.kt", self.KOTLIN), Block("Book.swift", self.SWIFT)],
            prompt="Review Book",
        )
        kotlin, swift = result.doc.blocks
        alias = result.mapping.alias_of("Book")
        self.assertIn(alias, kotlin.code)
        self.assertIn("struct %s" % alias, swift.code)
        self.assertEqual(swift.filename, alias + ".swift")
        fn = result.mapping.alias_of("searchBook")
        self.assertIn("fun %s()" % fn, kotlin.code)
        self.assertIn("func %s()" % fn, swift.code)
        self.assertEqual(result.doc.prompt, "Review %s" % alias)
        self.assertIsNone(check_roundtrip(self.KOTLIN, kotlin.code, result.mapping, languages.by_id("kotlin")))
        self.assertIsNone(
            check_roundtrip(self.SWIFT, swift.code, result.mapping, languages.by_id("swift"))
        )
        self.assertEqual(result.report.errors, [])

    def test_answer_per_language(self):
        result = _obfuscate([Block("Book.swift", 'let r = #"a"#\nstruct Book {}')])
        swift = result.doc.blocks[0].code
        text = "Change:\n```swift\n%s\n```\nArchivo: %s\n```\n%s\n```" % (
            swift, result.doc.blocks[0].filename, swift,
        )
        restored = restore_response(text, result.mapping)
        codes = [s["code"] for s in restored["segments"] if s["type"] == "code"]
        self.assertEqual(codes, ['let r = #"a"#\nstruct Book {}'] * 2)


class UnknownExtension(unittest.TestCase):
    def test_obfuscate_rejects_the_block(self):
        result = _obfuscate([Block("script.py", "secret = 1"), Block("A.kt", "class A")])
        self.assertEqual(len(result.doc.blocks), 1)
        self.assertEqual(
            result.report.errors,
            ["unsupported extension: .py (supported: %s)"
             % ", ".join(languages.supported_extensions())],
        )
        self.assertNotIn("secret", result.doc.blocks[0].code)

    def test_api_submission_rejected(self):
        with tempfile.TemporaryDirectory() as home:
            chat = ChatStore(home).create("test", "goal", [])
            with self.assertRaises(ChatError) as error:
                preview_turn_api(chat, "hello", [Fragment("View.m", "@interface X @end")])
            self.assertIn("unsupported extension: .m", str(error.exception))

    def test_api_swift_submission(self):
        with tempfile.TemporaryDirectory() as home:
            chat = ChatStore(home).create("test", "goal", [], "ios")
            preview = preview_turn_api(
                chat, "review", [Fragment("Book.swift", "struct Book { let bookTitle: String }")]
            )
            self.assertTrue(preview.ok, preview.error)
            self.assertIn("```swift\nstruct Cls1 { let prop1: String }\n```", preview.text)


if __name__ == "__main__":
    unittest.main()
