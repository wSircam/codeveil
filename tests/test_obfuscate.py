"""Tests for obfuscate: golden example, strings, comments,
package/import, terms, file names, NEW_ and continuing a chat."""

from __future__ import annotations

import os
import re
import unittest

from codeveil.core.obfuscate import Block, InputDoc, obfuscate
from codeveil.core.report import check_roundtrip
from codeveil.core.textproc import Options

from codeveil import languages  # noqa: E402

# There is no default language: the Kotlin lexer is named explicitly.
KOTLIN = languages.by_id("kotlin")


def build_doc():
    """Golden example."""
    return InputDoc(
        prompt=(
            "`searchBooks` in BookRepository calls `BookApi.search`. "
            "I want to add a language parameter that travels to the API."
        ),
        blocks=[
            Block(
                "BookRepository.kt",
                "package com.shop.books\n"
                "\n"
                "import javax.inject.Inject\n"
                "\n"
                "class BookRepository @Inject constructor(private val api: BookApi) {\n"
                "    // gets books from the server\n"
                "    fun searchBooks(title: String): List<Book> {\n"
                '        println("hello searching $title")\n'
                "        return api.search(title)\n"
                "    }\n"
                "}",
            ),
            Block(
                "BookApi.kt",
                "package com.shop.books\n\n"
                "import retrofit2.http.GET\n"
                "import retrofit2.http.Query\n\n"
                "interface BookApi {\n"
                '    @GET("books/search")\n'
                '    fun search(@Query("title") title: String): List<Book>\n'
                "}",
            ),
        ],
    )


class TestGolden(unittest.TestCase):
    """Complete golden example."""

    def setUp(self):
        self.result = obfuscate(build_doc(), Options())

    def test_prompt(self):
        self.assertEqual(
            self.result.doc.prompt,
            "`fn1` in Cls1 calls `Cls2.fn2`. I want to add a language parameter "
            "that travels to the API.",
        )

    def test_block_1(self):
        block = self.result.doc.blocks[0]
        self.assertEqual(block.filename, "Cls1.kt")
        self.assertEqual(
            block.code,
            "package com.pkg1.pkg2\n\n"
            "import javax.inject.Inject\n\n"
            "class Cls1 @Inject constructor(private val prop1: Cls2) {\n"
            "    fun fn1(prop2: String): List<Cls3> {\n"
            '        println("STR_1")\n'
            "        return prop1.fn2(prop2)\n"
            "    }\n"
            "}",
        )

    def test_block_2(self):
        block = self.result.doc.blocks[1]
        self.assertEqual(block.filename, "Cls2.kt")
        self.assertEqual(
            block.code,
            "package com.pkg1.pkg2\n\n"
            "import retrofit2.http.GET\n"
            "import retrofit2.http.Query\n\n"
            "interface Cls2 {\n"
            '    @GET("STR_2")\n'
            '    fun fn2(@Query("STR_3") prop2: String): List<Cls3>\n'
            "}",
        )

    def test_mapping(self):
        mapping = self.result.mapping
        self.assertEqual(mapping.files["BookRepository.kt"], "Cls1.kt")
        self.assertEqual(mapping.files["BookApi.kt"], "Cls2.kt")
        self.assertEqual(mapping.alias_of("BookRepository"), "Cls1")
        self.assertEqual(mapping.alias_of("BookApi"), "Cls2")
        self.assertEqual(mapping.alias_of("Book"), "Cls3")
        self.assertEqual(mapping.alias_of("api"), "prop1")
        self.assertEqual(mapping.alias_of("searchBooks"), "fn1")
        self.assertEqual(mapping.alias_of("search"), "fn2")
        self.assertEqual(mapping.alias_of("title"), "prop2")
        self.assertEqual(mapping.alias_of("shop"), "pkg1")
        self.assertEqual(mapping.alias_of("books"), "pkg2")

    def test_counts(self):
        self.assertEqual(
            self.result.report.counts,
            {"Cls": 3, "STR": 3, "fn": 2, "pkg": 2, "prop": 2},
        )
        self.assertEqual(self.result.report.strings_total, 3)
        self.assertEqual(self.result.report.strings_interpolated, 1)

    def test_no_errors(self):
        self.assertEqual(self.result.report.errors, [])


class TestStrings(unittest.TestCase):
    """The strings rule."""

    def setUp(self):
        self.result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[
                    Block(
                        "Example.kt",
                        'val a = "hello"\n'
                        'val b = "hello"\n'
                        'val blank = ""\n'
                        'val divider = ", "\n'
                        'val raw = """line1\nline2"""\n'
                        'val interp = "x = $name"\n',
                    )
                ],
            ),
            Options(),
        )
        self.code = self.result.doc.blocks[0].code

    def test_same_literal_same_alias(self):
        self.assertIn('val a = "STR_1"', self.code)
        self.assertIn('val b = "STR_1"', self.code)

    def test_empty_and_divider_are_kept(self):
        self.assertIn('= ""', self.code)
        self.assertIn('= ", "', self.code)

    def test_multiline_raw(self):
        self.assertIn('"STR_', self.code)

    def test_interpolation_counted(self):
        self.assertEqual(self.result.report.strings_interpolated, 1)


class TestComments(unittest.TestCase):
    """Comments."""

    def setUp(self):
        self.result = obfuscate(
            InputDoc(
                prompt="review the code",
                blocks=[
                    Block(
                        "Example.kt",
                        "class Example {\n"
                        "    // just a comment\n"
                        "    val x = 1 // at the end of the line\n"
                        "    fun searchPets(petName: String) {}\n"
                        "    //@ai review searchPets\n"
                        "}\n",
                    )
                ],
            ),
            Options(),
        )
        self.code = self.result.doc.blocks[0].code

    def test_comment_only_line_disappears(self):
        self.assertNotIn("just a comment", self.code)
        self.assertNotIn("\n\n\n", self.code)

    def test_comment_at_end_of_line(self):
        line = next(
            line for line in self.code.split("\n") if "val" in line
        )
        self.assertFalse(line.endswith(" "))

    def test_marked_comment_is_kept(self):
        self.assertIn("//@ai review fn1", self.code)

    def test_kdoc_is_removed(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[
                    Block(
                        "Example.kt",
                        "/** Documentation\n * of the class */\nclass Example {}",
                    )
                ],
            ),
            Options(),
        )
        self.assertNotIn("Documentation", result.doc.blocks[0].code)


class TestBackticks(unittest.TestCase):
    """Test with a name between backticks."""

    def test_name_between_backticks(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[
                    Block(
                        "Example.kt",
                        'class Example {\n'
                        '    @Test\n'
                        '    fun `returns empty when there are no pets`() {}\n'
                        '}\n',
                    )
                ],
            ),
            Options(),
        )
        code = result.doc.blocks[0].code
        self.assertNotIn("returns", code)
        self.assertNotIn("`", code)
        self.assertRegex(code, r"fun fn\d+\(\)")


class TestTerms(unittest.TestCase):
    """Sensitive terms."""

    def test_ident_with_term_is_obfuscated(self):
        result = obfuscate(
            InputDoc(
                prompt="review ShopApi",
                blocks=[Block("Example.kt", "class ShopApi {}")],
                terms=["shop"],
            ),
            Options(),
        )
        self.assertNotIn("ShopApi", result.doc.blocks[0].code)

    def test_term_in_prompt_with_capitals(self):
        result = obfuscate(
            InputDoc(
                prompt="review Shop and SHOP",
                blocks=[],
                terms=["shop"],
            ),
            Options(),
        )
        self.assertEqual(result.doc.prompt, "review TERM_1 and TERM_1")

    def test_short_term_gives_an_error(self):
        result = obfuscate(
            InputDoc(prompt="review", blocks=[], terms=["ab"]),
            Options(),
        )
        self.assertTrue(
            any("invalid" in error for error in result.report.errors)
        )


class TestFileNames(unittest.TestCase):
    """File names."""

    def test_stem_matches_the_class_alias(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("PetRepository.kt", "class PetRepository {}")],
            ),
            Options(),
        )
        self.assertEqual(result.doc.blocks[0].filename, "Cls1.kt")
        self.assertEqual(
            result.mapping.alias_of("PetRepository"), "Cls1"
        )

    def test_two_blocks_same_file(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[
                    Block("Pet.kt", "class Pet {}"),
                    Block("Pet.kt", "class Pet {}"),
                ],
            ),
            Options(),
        )
        names = [block.filename for block in result.doc.blocks]
        self.assertEqual(names[0], "Cls1.kt")
        self.assertEqual(names[1], "Cls1.kt #2")

    def test_stem_without_identifier(self):
        result = obfuscate(
            InputDoc(prompt="", blocks=[Block("build.gradle.kts", "plugins {}")]),
            Options(),
        )
        self.assertEqual(result.doc.blocks[0].filename, "File1.kts")


class TestPackageImport(unittest.TestCase):
    """package and import."""

    def test_package(self):
        result = obfuscate(
            InputDoc(prompt="", blocks=[Block("A.kt", "package com.shop.pets\nclass A {}")]),
            Options(),
        )
        self.assertIn("package com.pkg1.pkg2", result.doc.blocks[0].code)

    def test_allowlisted_import_stays_the_same(self):
        result = obfuscate(
            InputDoc(prompt="", blocks=[Block("A.kt", "import javax.inject.Inject\nclass A {}")]),
            Options(),
        )
        self.assertIn("import javax.inject.Inject", result.doc.blocks[0].code)

    def test_import_last_segment_shares_the_alias_with_the_class(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[
                    Block(
                        "Example.kt",
                        "import com.shop.pets.Pet\n"
                        "class Example {\n"
                        "    val pet: Pet? = null\n"
                        "}\n",
                    )
                ],
            ),
            Options(),
        )
        code = result.doc.blocks[0].code
        alias = result.mapping.alias_of("Pet")
        self.assertIn("import com.pkg1.pkg2.%s" % alias, code)
        self.assertIn(": %s?" % alias, code)

    def test_import_with_alias(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Example.kt", "import x.Y as Zeta\nclass Example {}")],
            ),
            Options(keep_short_names=False),
        )
        code = result.doc.blocks[0].code
        self.assertIn(" as ", code)
        self.assertNotIn("Zeta", code)


class TestNew(unittest.TestCase):
    """The NEW_ rule."""

    def test_new_in_code_stays_the_same(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Example.kt", "class Example {\n    fun NEW_validateAmount() {}\n}")],
            ),
            Options(),
        )
        self.assertIn("NEW_validateAmount", result.doc.blocks[0].code)
        self.assertIsNone(result.mapping.alias_of("NEW_validateAmount"))

    def test_new_in_prompt_without_error(self):
        result = obfuscate(
            InputDoc(prompt="add NEW_validateAmount to the flow", blocks=[]),
            Options(),
        )
        self.assertIn("NEW_validateAmount", result.doc.prompt)
        self.assertEqual(result.report.errors, [])


class TestContinueChat(unittest.TestCase):
    """Continuing with an existing Mapping."""

    def test_second_document_keeps_aliases(self):
        first = obfuscate(build_doc(), Options())
        second = obfuscate(
            InputDoc(
                prompt="`BookRepository` also needs `persist`",
                blocks=[Block("BookRepository.kt", "class BookRepository {}")],
            ),
            Options(),
            mapping=first.mapping,
        )
        self.assertEqual(
            second.mapping.alias_of("BookRepository"), "Cls1"
        )
        # 'persist' is new in prose: kind by shape (prop), and the counter
        # continues after fn1/fn2 and prop1/prop2 of the first one.
        self.assertEqual(
            second.mapping.alias_of("persist"), "prop3"
        )
        self.assertEqual(
            first.doc.blocks[0].filename, "Cls1.kt"
        )


class TestKeepShortNames(unittest.TestCase):
    """keep_short_names=False."""

    def test_short_name_is_obfuscated(self):
        result = obfuscate(
            InputDoc(prompt="", blocks=[Block("T.kt", "class T {}")]),
            Options(keep_short_names=False),
        )
        self.assertIn("class Cls1 {}", result.doc.blocks[0].code)

    def test_it_stays_unobfuscated(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Example.kt", "val entries = items.filter { it.active }")],
            ),
            Options(keep_short_names=False),
        )
        self.assertIn("it", result.doc.blocks[0].code)


FIXTURES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
# Classes, interfaces and objects declared with a PascalCase name.
DECLARED_CLASS_RE = re.compile(
    r"\b(?:class|interface|object)\s+([A-Z][A-Za-z0-9_]*)"
)


def _fixture_names() -> list:
    """.kt fixtures in tests/fixtures, in a stable order."""
    return sorted(name for name in os.listdir(FIXTURES_DIR) if name.endswith(".kt"))


def _read_fixture(name: str) -> str:
    with open(os.path.join(FIXTURES_DIR, name), encoding="utf-8") as handle:
        return handle.read()


class TestPromptLeaks(unittest.TestCase):
    """Code names with a capital do not stay real in the prompt."""

    def test_simple_pascal_from_the_code_is_replaced(self):
        result = obfuscate(
            InputDoc(
                prompt="Review Payment and the class Foo",
                blocks=[Block("Foo.kt", "class Foo { fun fooBar(p: Payment) {} }")],
                terms=[],
            ),
            Options(),
        )
        prompt = result.doc.prompt
        self.assertNotIn("Payment", prompt)
        self.assertNotIn("Foo", prompt)
        self.assertEqual(
            prompt,
            "Review %s and the class %s"
            % (result.mapping.alias_of("Payment"), result.mapping.alias_of("Foo")),
        )
        self.assertFalse(any("leak" in error for error in result.report.errors))
        self.assertEqual(result.report.plain_words_matching, [])

    def test_lowercase_from_the_code_stays_as_a_warning(self):
        result = obfuscate(
            InputDoc(
                prompt="the amount of Foo",
                blocks=[Block("Foo.kt", "class Foo { val amount = 1 }")],
            ),
            Options(),
        )
        self.assertEqual(
            result.doc.prompt, "the amount of %s" % result.mapping.alias_of("Foo")
        )
        self.assertEqual(result.report.plain_words_matching, ["amount"])
        self.assertFalse(any("leak" in error for error in result.report.errors))

    def test_allowlist_is_kept_in_the_prompt(self):
        result = obfuscate(
            InputDoc(
                prompt="Foo receives a String",
                blocks=[Block("Foo.kt", "class Foo(val s: String)")],
            ),
            Options(),
        )
        self.assertEqual(
            result.doc.prompt, "%s receives a String" % result.mapping.alias_of("Foo")
        )

    def test_marked_comment_with_simple_pascal(self):
        result = obfuscate(
            InputDoc(
                prompt="",
                blocks=[Block("Foo.kt", "class Foo {\n    //@ai review Foo here\n}")],
            ),
            Options(),
        )
        self.assertIn("//@ai review Cls1 here", result.doc.blocks[0].code)


class TestTermsWithPriority(unittest.TestCase):
    """A CamelCase term in the prompt becomes TERM_n, not Cls_n."""

    def test_camelcase_term_in_prompt(self):
        result = obfuscate(
            InputDoc(
                prompt="Problem in AcmeBank with SPEI",
                blocks=[Block("Foo.kt", "class Foo {}")],
                terms=["AcmeBank", "SPEI"],
            ),
            Options(),
        )
        self.assertEqual(result.doc.prompt, "Problem in TERM_1 with TERM_2")
        self.assertEqual(result.report.new_in_prompt, [])
        self.assertIsNone(result.mapping.alias_of("AcmeBank"))
        self.assertEqual(result.report.errors, [])

    def test_identifier_containing_a_term_is_obfuscated(self):
        code = "class AcmeBankClient {\n    fun pay() {}\n}\n"
        result = obfuscate(
            InputDoc(
                prompt="AcmeBankClient fails with AcmeBank",
                blocks=[Block("AcmeBankClient.kt", code)],
                terms=["AcmeBank"],
            ),
            Options(),
        )
        alias = result.mapping.alias_of("AcmeBankClient")
        self.assertIsNotNone(alias)
        self.assertEqual(result.doc.prompt, "%s fails with TERM_1" % alias)
        self.assertNotIn("AcmeBank", result.doc.blocks[0].code)
        self.assertNotIn("AcmeBank", result.doc.blocks[0].filename)
        self.assertEqual(result.report.errors, [])
        self.assertIsNone(
            check_roundtrip(code, result.doc.blocks[0].code, result.mapping, KOTLIN)
        )


class TestFixtureClassProperty(unittest.TestCase):
    """Property: no declared class of the fixture stays in the prompt."""

    def _check(self, name, terms):
        code = _read_fixture(name)
        declared = sorted(set(DECLARED_CLASS_RE.findall(code)))
        self.assertTrue(declared)
        prompt = "Review " + ", ".join(declared) + ". " + " and ".join(
            "(%s)" % item for item in declared
        )
        result = obfuscate(
            InputDoc(prompt=prompt, blocks=[Block(name, code)], terms=terms),
            Options(),
        )
        for declared_name in declared:
            pattern = r"\b%s\b" % re.escape(declared_name)
            self.assertIsNone(
                re.search(pattern, result.doc.prompt), "fixture %s" % name
            )
        self.assertFalse(
            any("original name" in error for error in result.report.errors)
        )
        self.assertIsNone(
            check_roundtrip(code, result.doc.blocks[0].code, result.mapping, KOTLIN)
        )

    def test_fixtures_without_terms(self):
        for name in _fixture_names():
            with self.subTest(fixture=name):
                self._check(name, [])

    def test_fixtures_with_terms(self):
        for name in _fixture_names():
            with self.subTest(fixture=name):
                self._check(name, ["pet"])
