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
        self.assertIn({"id": "kotlin", "extensions": [".kt", ".kts"], "name_key": "language.kotlin",
                       "tag": "kotlin", "variants": []}, config)
        self.assertIn({"id": "swift", "extensions": [".swift"], "name_key": "language.swift",
                       "tag": "swift", "variants": []}, config)
        xml = next(item for item in config if item["id"] == "xml")
        self.assertEqual(xml["name_key"], "language.xml")
        self.assertEqual(xml["tag"], "xml")
        self.assertEqual(xml["variants"], [{"id": "android", "name_key": "variant.xml.android"}])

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

    def test_regex_literals_are_hidden_like_strings(self):
        code = (
            "let digits = /\\d+/\n"
            "let pattern = #/user: (?<year>\\w+)/#\n"
            "let found = line.firstMatch(of: pattern)"
        )
        result = _obfuscate([Block("A.swift", code)])
        output = result.doc.blocks[0].code
        self.assertIn("/\\d+/", output)
        self.assertIn('"STR_1"', output)
        self.assertNotIn("user", output)
        failure = check_roundtrip(code, output, result.mapping, languages.by_id("swift"))
        self.assertIsNone(failure)

    def test_wrapper_storage_shares_the_alias(self):
        code = "struct Panel {\n    @Clamped var counter = 0\n    func reset() { _counter = Clamped() ; _ = $counter }\n}"
        result = _obfuscate([Block("A.swift", code)])
        output = result.doc.blocks[0].code
        alias = result.mapping.alias_of("counter")
        self.assertIn("_%s =" % alias, output)
        self.assertIn("$%s }" % alias, output)
        failure = check_roundtrip(code, output, result.mapping, languages.by_id("swift"))
        self.assertIsNone(failure)

    def test_modern_swift_vocabulary_is_kept(self):
        code = (
            "struct Handle: ~Copyable {\n"
            "    consuming func close() { discard self }\n"
            "}\n"
            "func pack<each Item>(_ items: repeat each Item) {}\n"
            "func send(_ box: sending Handle) async throws(Failure) {}\n"
            "nonisolated(nonsending) func load(_ a: isolated (any Actor)? = #isolation) async {}\n"
            "@concurrent func decode() async {}\n"
            "@attached(member, names: named(reset)) macro Resettable() = #externalMacro(module: \"M\", type: \"R\")\n"
            "let grid: InlineArray<4, Int> = [1, 2, 3, 4]\n"
            "@resultBuilder enum Lines { static func buildBlock(_ parts: String...) -> String { \"\" } }"
        )
        output = _obfuscate([Block("A.swift", code)]).doc.blocks[0].code
        for word in (
            "Copyable", "consuming", "discard", "each", "repeat", "sending",
            "nonsending", "isolation", "concurrent", "attached", "member",
            "named", "externalMacro", "InlineArray", "buildBlock",
        ):
            with self.subTest(word=word):
                self.assertRegex(output, r"\b%s\b" % word)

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
            chat = ChatStore(home).create("test", "goal", [])
            preview = preview_turn_api(
                chat, "review", [Fragment("Book.swift", "struct Book { let bookTitle: String }")]
            )
            self.assertTrue(preview.ok, preview.error)
            self.assertIn("```swift\nstruct Cls1 { let prop1: String }\n```", preview.text)



class Discovery(unittest.TestCase):
    def test_bundled_modules_are_registered(self):
        ids = sorted(language.id for language in languages.all_languages())
        self.assertEqual(ids, ["groovy", "java", "kotlin", "swift", "xml"])

    def test_every_bundled_module_exports_language(self):
        import importlib

        for language in languages.all_languages():
            module = importlib.import_module("codeveil.languages." + language.id)
            self.assertIs(module.LANGUAGE, language)

    def test_no_default_language(self):
        self.assertFalse(hasattr(languages, "DEFAULT"))
        self.assertFalse(hasattr(languages, "default"))
        self.assertIsNone(languages.by_filename("Makefile"))
        self.assertIsNone(languages.by_filename(".kt"))
        with self.assertRaises(ValueError):
            languages.for_file("NoExtension")
        self.assertEqual(languages.for_file("A.KT").id, "kotlin")

    def test_name_without_extension_is_rejected_by_obfuscate(self):
        result = _obfuscate([Block("Payment", "class Payment")])
        self.assertEqual(result.doc.blocks, [])
        self.assertEqual(result.report.errors, [languages.unsupported_message("Payment")])

    def test_split_filename(self):
        self.assertEqual(languages.split_filename("Foo.kt"), ("Foo", ".kt"))
        self.assertEqual(languages.split_filename("build.gradle.kts"), ("build.gradle", ".kts"))
        self.assertEqual(languages.split_filename("Foo.KT"), ("Foo", ".KT"))
        self.assertEqual(languages.split_filename("Foo"), ("Foo", ""))
        self.assertEqual(languages.split_filename(".hidden"), (".hidden", ""))

    def test_unit_keys(self):
        self.assertEqual(languages.unit_key("kotlin"), "kotlin")
        self.assertEqual(languages.unit_key("kotlin", ""), "kotlin")
        self.assertEqual(languages.unit_key("xml", "android"), "xml/android")
        self.assertEqual(languages.parse_unit("xml/android"), ("xml", "android"))
        self.assertEqual(languages.parse_unit("swift"), ("swift", ""))
        self.assertEqual(
            languages.sorted_units(["xml/android", "swift", "kotlin", "xml", "swift"]),
            ["kotlin", "swift", "xml", "xml/android"],
        )

    def test_variants_and_prompt_data(self):
        xml = languages.by_id("xml")
        self.assertEqual([variant.id for variant in xml.variants], ["android"])
        self.assertEqual(xml.variant("android").prompt_extra_keys,
                         ("prompt.extra.androidResources",))
        self.assertEqual(xml.prompt_extra_keys, ())
        for language in languages.all_languages():
            self.assertEqual(language.name_key, "language." + language.id)
            self.assertTrue(language.prompt_new_example.startswith(("NEW_", "@+id/NEW_")))
            self.assertTrue(language.prompt_file_example)
            if language.id != "xml":
                self.assertEqual(language.variants, ())
        self.assertTrue(languages.is_variant(xml, "android"))
        self.assertTrue(languages.is_variant(xml, ""))
        self.assertTrue(languages.is_variant(xml, "auto"))
        self.assertFalse(languages.is_variant(xml, "maven"))
        self.assertFalse(languages.is_variant(languages.by_id("kotlin"), "android"))


LAYOUT = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"\n'
    '    android:layout_width="match_parent">\n'
    '    <TextView android:id="@+id/tv_title" />\n'
    "</LinearLayout>\n"
)
POM = (
    '<?xml version="1.0"?>\n'
    '<project xmlns="http://maven.apache.org/POM/4.0.0">\n'
    "  <groupId>com.example</groupId>\n"
    "</project>\n"
)


class DetectVariant(unittest.TestCase):
    def test_full_layout(self):
        self.assertEqual(languages.detect_variant("xml", LAYOUT), "android")

    def test_partial_snippet_with_one_android_attribute(self):
        self.assertEqual(
            languages.detect_variant("xml", '<Button android:text="@string/ok"/>'), "android")

    def test_resources_root(self):
        self.assertEqual(languages.detect_variant(
            "xml", '<resources>\n  <string name="ok">OK</string>\n</resources>'), "android")

    def test_self_closing_resources_root(self):
        for text in ("<resources/>", "<resources />",
                     '<?xml version="1.0" encoding="utf-8"?>\n<resources/>\n'):
            self.assertEqual(languages.detect_variant("xml", text), "android", text)
        # Only the exact root name: a longer element name is not a marker.
        self.assertEqual(languages.detect_variant("xml", "<resourcesList/>"), "")

    def test_generic_xml(self):
        self.assertEqual(languages.detect_variant("xml", POM), "")
        self.assertEqual(languages.detect_variant("xml", "<TextView />"), "")
        # A namespaced attribute whose prefix only ends in android is not a marker.
        self.assertEqual(languages.detect_variant("xml", '<a notandroid:x="1"/>'), "")

    def test_language_without_variants(self):
        self.assertEqual(languages.detect_variant("kotlin", 'val x = "android:text"'), "")
        self.assertEqual(languages.detect_variant("cobol", LAYOUT), "")

    def test_only_the_start_of_the_text_is_searched(self):
        filler = "<a/>\n" * (languages.DETECT_LIMIT // 5 + 1)
        self.assertEqual(languages.detect_variant("xml", filler + LAYOUT), "")
        self.assertEqual(languages.detect_variant("xml", LAYOUT + filler), "android")

    def test_two_matching_variants_give_the_generic_one(self):
        import dataclasses

        fake = dataclasses.replace(
            languages.by_id("xml"), id="zzmarkup", extensions=(".zzmarkup",),
            variants=(
                languages.Variant(id="one", markers=(r"<shared",)),
                languages.Variant(id="two", markers=(r"<shared", r"<two")),
            ),
        )
        languages.register(fake)
        self.addCleanup(languages._REGISTRY.pop, "zzmarkup", None)
        self.addCleanup(languages._MARKERS.pop, "zzmarkup", None)
        self.assertEqual(languages.detect_variant("zzmarkup", "<shared/>"), "")
        self.assertEqual(languages.detect_variant("zzmarkup", "<two/>"), "two")
        self.assertEqual(languages.detect_variant("zzmarkup", "<other/>"), "")


class ParsesCleanly(unittest.TestCase):
    CASES = {
        "kotlin": ('fun a() { val s = "x" /* c */ }', 'fun a() { val s = "x }', "fun a() { (", "/* open"),
        "java": ('class A { char c = \'x\'; String s = "a\\\\"; }', 'class A { String s = "a\\"; }',
                 "class A { ]", "int x; /* open"),
        "groovy": ("dependencies { implementation 'a:b:1.0' }", "dependencies { 'open }",
                   "dependencies {", "x /* open"),
        "swift": ('func a() { let s = #"q"# }', 'let s = "open', "func a() { [ }", "/* open"),
        "xml": (LAYOUT, "<LinearLayout><TextView></LinearLayout>", "<a b=\"1>", "<a/><!-- open"),
    }

    def test_every_bundled_language_has_the_hook(self):
        for language in languages.all_languages():
            self.assertIsNotNone(language.parses_cleanly, language.id)

    def test_clean_and_broken_samples(self):
        for language_id, (clean, *broken) in self.CASES.items():
            check = languages.by_id(language_id).parses_cleanly
            with self.subTest(language=language_id):
                self.assertTrue(check(clean))
                for text in broken:
                    self.assertFalse(check(text), text)

    def test_xml_fragment_with_several_roots_and_undeclared_prefix(self):
        check = languages.by_id("xml").parses_cleanly
        self.assertTrue(check('<Button android:text="a"/>\n<Button android:text="b"/>'))
        self.assertFalse(check('<!DOCTYPE x [<!ENTITY e "boom">]><x>&e;</x>'))


if __name__ == "__main__":
    unittest.main()
