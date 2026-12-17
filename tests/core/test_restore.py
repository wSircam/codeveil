"""Tests for restore: token round trip, NEW_, unknown aliases, suspicious
compounds, STR_n, names with spaces, incomplete code, exact whitespace and
odd inputs."""

from __future__ import annotations

import unittest

from codeveil.core.lexer import tokenize
from codeveil.core.mapping import Mapping
from codeveil.core.obfuscate import Block, InputDoc, obfuscate
from codeveil.core.restore import restore_code, restore_filename, restore_plain, restore_prose
from codeveil.core.textproc import Options

from codeveil import languages  # noqa: E402

# There is no default language: the Kotlin lexer is named explicitly.
KOTLIN = languages.by_id("kotlin")

IGNORED_TOKENS = ("WS", "COMMENT")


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


def build_mapping():
    """Map with fn1..fn10, Cls1/Cls2, STR_1..3, TERM_1 and files."""
    mapping = Mapping()
    for index in range(1, 11):
        mapping.ensure_symbol("method%d" % index, "fn")
    mapping.ensure_symbol("BookRepository", "Cls")
    mapping.ensure_symbol("BookApi", "Cls")
    mapping.ensure_symbol("name with space", "prop")
    mapping.ensure_string('"hello world"')
    mapping.ensure_string('"""line 1\nline 2"""')
    mapping.ensure_string('"total: $amount"')
    mapping.ensure_term("shop")
    mapping.ensure_file("BookRepository.kt", "Cls1.kt")
    mapping.ensure_file("BookApi.kt", "Cls2.kt")
    mapping.ensure_file("build.gradle.kts", "File1.kts")
    return mapping


def tokens_without_noise(text):
    """Stream of (type, text) without WS or COMMENT."""
    return [
        (token.type, token.text)
        for token in tokenize(text)
        if token.type not in IGNORED_TOKENS
    ]


class TestRoundTrip(unittest.TestCase):
    """restore_code(obfuscate(x)) matches token by token."""

    def setUp(self):
        self.doc = build_doc()
        self.result = obfuscate(self.doc, Options())

    def test_blocks(self):
        for original, obfuscated in zip(self.doc.blocks, self.result.doc.blocks):
            restored = restore_code(obfuscated.code, self.result.mapping, KOTLIN)
            self.assertEqual(
                tokens_without_noise(original.code),
                tokens_without_noise(restored.text),
                "block %s" % obfuscated.filename,
            )

    def test_prompt(self):
        restored = restore_prose(self.result.doc.prompt, self.result.mapping)
        self.assertEqual(restored.text, self.doc.prompt)


class TestNew(unittest.TestCase):
    """NEW_ names are listed and stay as they are."""

    def test_new_in_code(self):
        result = restore_code(
            "val NEW_language = NEW_language\nNEW_language()",
            build_mapping(), KOTLIN,
        )
        self.assertEqual(result.new_names, {"NEW_language": 3})
        self.assertIn("NEW_language", result.text)
        self.assertEqual(result.unknown_aliases, [])

    def test_new_in_prose(self):
        result = restore_prose("rename NEW_language and NEW_other", build_mapping())
        self.assertEqual(result.new_names, {"NEW_language": 1, "NEW_other": 1})


class TestUnknown(unittest.TestCase):
    """An unknown alias goes to unknown_aliases unchanged."""

    def test_in_code(self):
        result = restore_code("val x = fn99(x)", build_mapping(), KOTLIN)
        self.assertEqual(result.text, "val x = fn99(x)")
        self.assertEqual(result.unknown_aliases, ["fn99"])

    def test_in_prose(self):
        result = restore_prose("review fn99", build_mapping())
        self.assertEqual(result.unknown_aliases, ["fn99"])

    def test_unknown_str(self):
        result = restore_code('val s = "STR_9"', build_mapping(), KOTLIN)
        self.assertEqual(result.text, 'val s = "STR_9"')
        self.assertEqual(result.unknown_aliases, ["STR_9"])


class TestCompounds(unittest.TestCase):
    """Suspicious compounds with a suggestion; fn1 vs fn10."""

    def test_suspicious(self):
        result = restore_code("Cls2Impl getFn3 mockCls2", build_mapping(), KOTLIN)
        tokens = [entry["token"] for entry in result.suspicious]
        self.assertEqual(tokens, ["Cls2Impl", "getFn3", "mockCls2"])
        suggestions = {entry["token"]: entry["suggestion"] for entry in result.suspicious}
        self.assertEqual(suggestions["Cls2Impl"], "BookApiImpl")
        self.assertEqual(suggestions["getFn3"], "getmethod3")
        self.assertEqual(suggestions["mockCls2"], "mockBookApi")
        self.assertEqual(result.text, "Cls2Impl getFn3 mockCls2")

    def test_fn1_and_fn10(self):
        result = restore_code("fn1 fn10 fn1", build_mapping(), KOTLIN)
        self.assertEqual(result.text, "method1 method10 method1")
        self.assertEqual(result.suspicious, [])


class TestStrings(unittest.TestCase):
    """Whole STR_n, inside another string and in comments."""

    def setUp(self):
        self.mapping = build_mapping()

    def test_whole(self):
        result = restore_code('val s = "STR_1"', self.mapping, KOTLIN)
        self.assertEqual(result.text, 'val s = "hello world"')

    def test_whole_raw(self):
        result = restore_code('val s = "STR_2"', self.mapping, KOTLIN)
        self.assertEqual(result.text, 'val s = """line 1\nline 2"""')

    def test_inside_another(self):
        result = restore_code('val s = "x STR_1 y"', self.mapping, KOTLIN)
        self.assertEqual(result.text, 'val s = "x hello world y"')
        self.assertEqual(result.warnings, [])

    def test_interpolated_inside_another(self):
        result = restore_code('val s = "a STR_3 b"', self.mapping, KOTLIN)
        self.assertEqual(result.text, 'val s = "a total: $amount b"')
        self.assertEqual(len(result.warnings), 1)
        self.assertIn("interpolation", result.warnings[0])

    def test_in_comment(self):
        result = restore_code("//@ai review STR_1 and Cls1", self.mapping, KOTLIN)
        self.assertEqual(result.text, '//@ai review "hello world" and BookRepository')

    def test_quoted_in_comment_keeps_one_pair_of_quotes(self):
        result = restore_code('//@ai review "STR_1" and Cls1', self.mapping, KOTLIN)
        self.assertEqual(result.text, '//@ai review "hello world" and BookRepository')

    def test_prose_bare_and_quoted(self):
        result = restore_prose('Use STR_1, "STR_1" or \'STR_1\' in `"STR_1"`.', self.mapping)
        self.assertEqual(result.text, 'Use "hello world", "hello world" or "hello world"'
                                      ' in `"hello world"`.')
        self.assertEqual(result.unknown_aliases, [])

    def test_prose_quoted_unknown_alias_stays(self):
        result = restore_prose('See "STR_99".', self.mapping)
        self.assertEqual(result.text, 'See "STR_99".')
        self.assertEqual(result.unknown_aliases, ["STR_99"])


class TestNamesWithSpaces(unittest.TestCase):
    """Names with spaces are restored between backticks."""

    def test_backticks(self):
        result = restore_code("val x = `prop1`", build_mapping(), KOTLIN)
        self.assertEqual(result.text, "val x = `name with space`")


class TestIncompleteCode(unittest.TestCase):
    """Incomplete code warnings; `...` inside a string does not count."""

    def test_warnings(self):
        code = (
            "fun fn1(...) {\n"
            "...\n"
            "    // rest unchanged\n"
            "}\n"
            "// existing code\n"
            "// no changes\n"
            'val x = println("...")\n'
        )
        result = restore_code(code, build_mapping(), KOTLIN)
        flagged = [warning for warning in result.warnings if "line" in warning]
        self.assertEqual(len(flagged), 5)
        self.assertFalse(any("line 7" in warning for warning in result.warnings))


class TestExactWhitespace(unittest.TestCase):
    """Whitespace is kept exactly."""

    def test_spaces(self):
        original = "fn1 (  x,\n\t y )  \n\n  z"
        result = restore_code(original, build_mapping(), KOTLIN)
        self.assertEqual(result.text, "method1 (  x,\n\t y )  \n\n  z")

    def test_unchanged_without_aliases(self):
        original = "  a  +  b\n\tc"
        result = restore_code(original, build_mapping(), KOTLIN)
        self.assertEqual(result.text, original)


class TestOddInputs(unittest.TestCase):
    """Empty, only text, broken markers: never an exception."""

    def test_odd(self):
        odd = ["", "   \n\t", "loose text only", "`Cls1", "fn1(", "\x00 end"]
        for text in odd:
            for restore in (restore_code, restore_prose):
                result = restore(text, build_mapping())
                self.assertIsInstance(result.text, str)


class TestRestoreProse(unittest.TestCase):
    """Prose restoration: aliases, TERM_n, STR_n and NEW_."""

    def test_prose(self):
        result = restore_prose(
            "review Cls1 and TERM_1; use STR_1", build_mapping()
        )
        self.assertEqual(
            result.text, 'review BookRepository and shop; use "hello world"'
        )


class TestRestoreFilename(unittest.TestCase):
    """File names."""

    def setUp(self):
        self.mapping = build_mapping()

    def test_known_alias(self):
        self.assertEqual(restore_filename("Cls1.kt", self.mapping), "BookRepository.kt")
        self.assertEqual(restore_filename("Cls2.kt", self.mapping), "BookApi.kt")
        self.assertEqual(restore_filename("File1.kts", self.mapping), "build.gradle.kts")

    def test_duplicate_marker(self):
        notes = []
        restored = restore_filename("Cls1.kt #2", self.mapping, notes)
        self.assertEqual(restored, "BookRepository.kt")
        self.assertEqual(len(notes), 1)

    def test_version_suffix(self):
        notes = []
        restored = restore_filename("Cls1__2.kt", self.mapping, notes)
        self.assertEqual(restored, "BookRepository.kt")
        self.assertEqual(len(notes), 1)

    def test_new_file(self):
        self.assertEqual(restore_filename("NEW_Something.kt", self.mapping), "NEW_Something.kt")

    def test_unknown(self):
        notes = []
        self.assertIsNone(restore_filename("Odd.txt", self.mapping, notes))
        self.assertEqual(len(notes), 1)
        self.assertIn("unknown", notes[0])


class TestPlainRestore(unittest.TestCase):
    """Language-neutral restoration (unknown language): no lexer."""

    def setUp(self):
        self.mapping = Mapping()
        self.mapping.ensure_symbol("BookRepository", "Cls")
        self.mapping.ensure_symbol("searchBooks", "fn")
        self.mapping.ensure_string('"hello"')

    def test_aliases_strings_and_new_names(self):
        result = restore_plain('Cls1.fn1("STR_1") then NEW_x and fn9', self.mapping)
        self.assertEqual(result.text, 'BookRepository.searchBooks("hello") then NEW_x and fn9')
        self.assertEqual(result.new_names, {"NEW_x": 1})
        self.assertEqual(result.unknown_aliases, ["fn9"])
        self.assertEqual(result.restored_aliases, ["Cls1", "fn1", "STR_1"])

    def test_restore_code_without_language_is_plain(self):
        text = "Cls1 // fn1\n..."
        self.assertEqual(restore_code(text, self.mapping).text,
                         restore_plain(text, self.mapping).text)
        self.assertTrue(restore_plain(text, self.mapping).warnings)

    def test_restored_aliases_with_a_language(self):
        result = restore_code("Cls1.fn1(Cls1)", self.mapping, KOTLIN)
        self.assertEqual(result.restored_aliases, ["Cls1", "fn1"])
        # Not a dataclass field: it stays out of asdict and the views.
        import dataclasses

        self.assertNotIn("restored_aliases", dataclasses.asdict(result))


if __name__ == "__main__":
    unittest.main()


class TestFileAliases(unittest.TestCase):
    """A file without a symbol travels as File<n>.<ext>; prose and comments
    that name it get the real stem back."""

    def setUp(self):
        from codeveil.core.allowlist import Allowlist
        self.mapping = Mapping()
        doc = InputDoc(prompt="", blocks=[Block("app/src/DeskUtils.kt", "fun retrieveDeskInfo() = 1\n")],
                       terms=[])
        result = obfuscate(doc, Options(), mapping=self.mapping, allowlist=Allowlist.load_default())
        self.assertEqual(result.doc.blocks[0].filename, "File1.kt")

    def test_prose_with_duplicate_marker(self):
        result = restore_prose("Compare File1.kt and File1.kt #2.", self.mapping)
        self.assertEqual(result.text, "Compare DeskUtils.kt and DeskUtils.kt #2.")
        self.assertEqual(result.unknown_aliases, [])

    def test_comment(self):
        result = restore_code("// moved from File1.kt\nfun fn1() = 1", self.mapping, KOTLIN)
        self.assertEqual(result.text, "// moved from DeskUtils.kt\nfun retrieveDeskInfo() = 1")

    def test_unknown_file_alias_is_noted(self):
        result = restore_prose("See File7.kt.", self.mapping)
        self.assertEqual(result.text, "See File7.kt.")
        self.assertEqual(result.unknown_aliases, ["File7"])


class TestTermsInStringsAndOtherCase(unittest.TestCase):
    """A sensitive term the AI writes inside a new string or in lower case."""

    def setUp(self):
        self.mapping = build_mapping()
        self.kotlin = KOTLIN

    def test_term_inside_a_new_string_literal(self):
        code = 'val url = "https://TERM_1.internal/api"'
        result = restore_code(code, self.mapping, self.kotlin)
        self.assertIn('"https://shop.internal/api"', result.text)

    def test_lowercase_term_alias_in_string_ident_and_prose(self):
        code = 'val term_1 = "https://term_1.internal"'
        result = restore_code(code, self.mapping, self.kotlin)
        self.assertEqual(result.text, 'val shop = "https://shop.internal"')
        self.assertEqual(restore_prose("Check term_1 and TERM_1.", self.mapping).text,
                         "Check shop and shop.")
        self.assertIn("https://shop.internal",
                      restore_plain('url = "https://term_1.internal"', self.mapping).text)

    def test_unknown_or_embedded_terms_stay(self):
        code = 'val a = "xterm_1 TERM_9"'
        self.assertEqual(restore_code(code, self.mapping, self.kotlin).text, code)

    def test_term_glued_to_an_invented_name(self):
        code = 'val term_1config = my_TERM_1 + TERM_1Api()'
        result = restore_code(code, self.mapping, self.kotlin)
        self.assertEqual(result.text, 'val shopconfig = my_shop + shopApi()')
        self.assertEqual(restore_prose("see term_1config", self.mapping).text, "see shopconfig")
        # Another alias (TERM_12) or a letter before it is not a term.
        self.assertEqual(restore_code("val a = TERM_12 + xterm_1", self.mapping, self.kotlin).text,
                         "val a = TERM_12 + xterm_1")
