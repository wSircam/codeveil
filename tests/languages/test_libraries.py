"""Library packs (data/libs): format, loading and their place in the allowlist."""

from __future__ import annotations

import os
import tempfile
import unittest

from codeveil.languages import libraries
from codeveil.core.allowlist import Allowlist
from codeveil.core.checks import check_allowlist
from codeveil.languages.libraries import PackFormatError, parse_pack

RETROFIT = """# Retrofit
@name Retrofit
@ecosystem jvm
@packages retrofit2.

Body
Call
awaitResponse @since 2.6
oldThing @since 2.0 @until 2.9
"""


class TestParse(unittest.TestCase):
    def test_full_pack(self):
        pack = parse_pack("retrofit", RETROFIT)
        self.assertEqual(pack.name, "Retrofit")
        self.assertEqual(pack.ecosystem, "jvm")
        self.assertEqual(pack.packages, ("retrofit2.",))
        self.assertEqual(pack.names["Body"], ("", ""))
        self.assertEqual(pack.names["awaitResponse"], ("2.6", ""))
        self.assertEqual(pack.names["oldThing"], ("2.0", "2.9"))

    def test_errors(self):
        cases = {
            "missing name": "@ecosystem jvm\nBody\n",
            "missing ecosystem": "@name R\nBody\n",
            "no names": "@name R\n@ecosystem jvm\n",
            "unknown header": "@name R\n@ecosystem jvm\n@color red\nBody\n",
            "repeated header": "@name R\n@name S\n@ecosystem jvm\nBody\n",
            "header after names": "@name R\nBody\n@ecosystem jvm\n",
            "bad package": "@name R\n@ecosystem jvm\n@packages Retrofit2\nBody\n",
            "bad module": "@name R\n@ecosystem swift\n@modules Swift.Data\nBody\n",
            "bad identifier": "@name R\n@ecosystem jvm\nBo-dy\n",
            "duplicate": "@name R\n@ecosystem jvm\nBody\nBody\n",
            "bad tag": "@name R\n@ecosystem jvm\nBody @from 2\n",
            "bad version": "@name R\n@ecosystem jvm\nBody @since two\n",
            "odd tag": "@name R\n@ecosystem jvm\nBody @since\n",
            "non ascii": "@name R\n@ecosystem jvm\nB\u00f3dy\n",
            "bad verified": "@name R\n@ecosystem jvm\n@verified 2.x\nBody\n",
        }
        for label, text in cases.items():
            with self.subTest(label):
                with self.assertRaises(PackFormatError) as caught:
                    parse_pack("r", text)
                # The message never quotes the line.
                self.assertNotIn("Bo", str(caught.exception))

    def test_verified_versions(self):
        pack = parse_pack("r", "@name R\n@ecosystem jvm\n@verified 2.9.0 2.11.0\nBody\n")
        self.assertEqual(pack.verified, ("2.9.0", "2.11.0"))
        self.assertEqual(parse_pack("retrofit", RETROFIT).verified, ())

    def test_verified_does_not_change_the_names(self):
        plain = parse_pack("r", "@name R\n@ecosystem jvm\nBody\n")
        tested = parse_pack("r", "@name R\n@ecosystem jvm\n@verified 1.0\nBody\n")
        self.assertEqual(plain.names, tested.names)

    def test_type_and_member_differ_in_case(self):
        pack = parse_pack("r", "@name R\n@ecosystem jvm\nBody\n# Members\nbody\n")
        self.assertEqual(set(pack.names), {"Body", "body"})

    def test_invalid_id(self):
        with self.assertRaises(PackFormatError):
            parse_pack("Retrofit_2", RETROFIT)


class TestBuiltinPacks(unittest.TestCase):
    def test_builtin_packs_load(self):
        ids = [pack.id for pack in libraries.builtin_packs()]
        for expected in ("retrofit", "room", "dagger", "hilt", "rxjava2", "junit4"):
            self.assertIn(expected, ids)

    def test_every_builtin_file_is_valid(self):
        folder = libraries.builtin_dir()
        files = sorted(name for name in os.listdir(folder) if name.endswith(".txt"))
        self.assertEqual(len(files), len(libraries.builtin_packs()))

    def test_pack_names_and_prefixes_reach_the_allowlist(self):
        allow = Allowlist.load_default(active_units=("kotlin",))
        for name in ("Call", "Inject", "Dao", "Timber", "whenever"):
            self.assertEqual(allow.category_of(name), "libs", name)
        for package in ("retrofit2.http", "io.reactivex.schedulers", "dagger.hilt", "okhttp3"):
            self.assertTrue(allow.keeps_package(package), package)
        for unit in ("java", "groovy", "xml/android"):
            self.assertTrue(Allowlist.load_default(active_units=(unit,))
                            .keeps_package("retrofit2.http"), unit)

    def test_swift_does_not_get_jvm_packs(self):
        allow = Allowlist.load_default(active_units=("swift",))
        self.assertNotEqual(allow.category_of("Retrofit"), "libs")

    def test_kotlin_does_not_get_swift_packs(self):
        allow = Allowlist.load_default(active_units=("kotlin",))
        self.assertNotEqual(allow.category_of("ModelContainer"), "libs")


class TestSwiftModules(unittest.TestCase):
    def test_modules_header(self):
        pack = parse_pack("data", "@name D\n@ecosystem swift\n@modules SwiftData\nModel\nSwiftData\n")
        self.assertEqual(pack.modules, ("SwiftData",))
        self.assertEqual(pack.packages, ())

    def test_import_of_the_module_turns_the_pack_on(self):
        self.assertEqual(libraries.detect(["SwiftData"]), {"swiftdata"})
        self.assertEqual(libraries.detect(["Testing", "RegexBuilder"]),
                         {"swift-testing", "regexbuilder"})
        self.assertEqual(libraries.detect(["XCTest"]), {"xctest"})
        self.assertEqual(libraries.detect(["SwiftDataKit", "MyTesting"]), set())

    def test_names_only_count_when_the_pack_is_on(self):
        off = Allowlist.load_default(active_units=("swift",), active_packs=frozenset())
        on = Allowlist.load_default(active_units=("swift",), active_packs=frozenset({"swiftdata"}))
        for name in ("SwiftData", "Model", "ModelContext", "deleteRule"):
            with self.subTest(name=name):
                self.assertFalse(off.keeps(name))
                self.assertTrue(on.keeps(name))

    def test_swift_chat_keeps_imported_framework_names(self):
        from codeveil.chat.turns import Fragment, detect_packs

        code = "import SwiftData\nimport Testing\n@Model final class Note {}\n"
        self.assertEqual(
            detect_packs([Fragment(filename="Note.swift", code=code)]),
            {"swiftdata", "swift-testing"},
        )


class TestCheckPacks(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        os.makedirs(os.path.join(self._tmp.name, "libs"))

    def write(self, name, text):
        with open(os.path.join(self._tmp.name, "libs", name), "w", encoding="utf-8") as handle:
            handle.write(text)

    def test_valid_pack(self):
        self.write("retrofit.txt", RETROFIT.replace("awaitResponse", "Callx"))
        self.assertEqual(check_allowlist(self._tmp.name), [])

    def test_invalid_pack_is_reported(self):
        self.write("retrofit.txt", "@name R\nBody\n")
        self.assertEqual(check_allowlist(self._tmp.name),
                         ["libs/retrofit.txt:0: missing @ecosystem header"])

    def test_unsorted_pack_is_reported(self):
        self.write("r.txt", "@name R\n@ecosystem jvm\nCall\nBody\n")
        self.assertEqual(check_allowlist(self._tmp.name), ["libs/r.txt:4: unsorted block"])


if __name__ == "__main__":
    unittest.main()
