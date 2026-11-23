"""Tests del lexer (08, seccion A)."""

from __future__ import annotations

import random
import unittest
from pathlib import Path

from ofuscador.lexer import (
    TOKEN_CHAR,
    TOKEN_COMMENT,
    TOKEN_IDENT,
    TOKEN_NUMBER,
    TOKEN_PUNCT,
    TOKEN_STRING,
    TOKEN_WS,
    tokenize,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures"

RANDOM_ALPHABET = [
    "a", "Z", "_", "0", "1", '"', "'", "`", "$", "{", "}", "(", ")",
    "/", "*", "\\", ".", ":", "@", "\n", "\r", "\t", " ",
]


def token_types(tokens):
    return [token.type for token in tokens]


def token_texts(tokens):
    return [token.text for token in tokens]


class LosslessPropertyTest(unittest.TestCase):
    """La salida concatenada reproduce la entrada exacta."""

    def test_lossless_on_each_fixture(self) -> None:
        for fixture_path in sorted(FIXTURES_DIR.glob("*.kt")):
            with self.subTest(fixture=fixture_path.name):
                source = fixture_path.read_text(encoding="utf-8")
                tokens = tokenize(source)
                self.assertEqual("".join(token.text for token in tokens), source)

    def test_lossless_on_200_random_strings(self) -> None:
        generator = random.Random(20261106)
        for index in range(200):
            length = generator.randint(0, 60)
            source = "".join(
                generator.choice(RANDOM_ALPHABET) for _ in range(length)
            )
            with self.subTest(index=index):
                tokens = tokenize(source)
                self.assertEqual("".join(token.text for token in tokens), source)

    def test_no_exception_on_weird_inputs(self) -> None:
        weird_inputs = ["", "   ", '"', "/*", "${"]
        for source in weird_inputs:
            with self.subTest(source=repr(source)):
                tokens = tokenize(source)
                self.assertEqual("".join(token.text for token in tokens), source)


class CommentTest(unittest.TestCase):
    def test_line_comment_excludes_newline(self) -> None:
        tokens = tokenize("// hola\nx")
        self.assertEqual(token_types(tokens), [TOKEN_COMMENT, TOKEN_WS, TOKEN_IDENT])
        self.assertEqual(token_texts(tokens)[0], "// hola")
        self.assertEqual(token_texts(tokens)[1], "\n")

    def test_block_comment(self) -> None:
        tokens = tokenize("/* uno */x")
        self.assertEqual(token_types(tokens), [TOKEN_COMMENT, TOKEN_IDENT])
        self.assertEqual(token_texts(tokens)[0], "/* uno */")

    def test_nested_block_comment(self) -> None:
        tokens = tokenize("/* a /* b */ c */x")
        self.assertEqual(token_types(tokens), [TOKEN_COMMENT, TOKEN_IDENT])
        self.assertEqual(token_texts(tokens)[0], "/* a /* b */ c */")

    def test_unclosed_block_comment_reaches_end(self) -> None:
        tokens = tokenize("/* sin cerrar")
        self.assertEqual(token_types(tokens), [TOKEN_COMMENT])
        self.assertEqual(token_texts(tokens)[0], "/* sin cerrar")

    def test_kdoc_is_comment(self) -> None:
        tokens = tokenize("/** doc */\n")
        self.assertEqual(token_types(tokens), [TOKEN_COMMENT, TOKEN_WS])
        self.assertEqual(token_texts(tokens)[0], "/** doc */")


class StringTest(unittest.TestCase):
    def test_string_with_escaped_quote(self) -> None:
        tokens = tokenize('"a\\"b"')
        self.assertEqual(token_types(tokens), [TOKEN_STRING])
        self.assertEqual(token_texts(tokens)[0], '"a\\"b"')

    def test_template_with_nested_quotes_is_one_token(self) -> None:
        tokens = tokenize('"x ${foo("y")} z"')
        self.assertEqual(token_types(tokens), [TOKEN_STRING])
        self.assertEqual(token_texts(tokens)[0], '"x ${foo("y")} z"')

    def test_template_with_mapof_and_index(self) -> None:
        tokens = tokenize('"${mapOf("a" to 1)["a"]}"')
        self.assertEqual(token_types(tokens), [TOKEN_STRING])
        self.assertEqual(token_texts(tokens)[0], '"${mapOf("a" to 1)["a"]}"')

    def test_multiline_raw_string_with_loose_quotes(self) -> None:
        source = '"""linea "con" comillas\nmas texto"""'
        tokens = tokenize(source)
        self.assertEqual(token_types(tokens), [TOKEN_STRING])
        self.assertEqual(token_texts(tokens)[0], source)

    def test_raw_string_closing_with_four_quotes(self) -> None:
        source = '"""contenido""""'
        tokens = tokenize(source)
        self.assertEqual(token_types(tokens), [TOKEN_STRING])
        self.assertEqual(token_texts(tokens)[0], '"""contenido""""')

    def test_unclosed_normal_string_stops_before_newline(self) -> None:
        tokens = tokenize('"sin cerrar\nx')
        self.assertEqual(token_types(tokens), [TOKEN_STRING, TOKEN_WS, TOKEN_IDENT])
        self.assertEqual(token_texts(tokens)[0], '"sin cerrar')

    def test_simple_interpolation_stays_inside_token(self) -> None:
        tokens = tokenize('"hola $nombre"')
        self.assertEqual(token_types(tokens), [TOKEN_STRING])
        self.assertEqual(token_texts(tokens)[0], '"hola $nombre"')


class CharLiteralTest(unittest.TestCase):
    def test_simple_char(self) -> None:
        tokens = tokenize("'a'")
        self.assertEqual(token_types(tokens), [TOKEN_CHAR])
        self.assertEqual(token_texts(tokens)[0], "'a'")

    def test_escaped_newline_char(self) -> None:
        tokens = tokenize("'\\n'")
        self.assertEqual(token_types(tokens), [TOKEN_CHAR])
        self.assertEqual(token_texts(tokens)[0], "'\\n'")

    def test_escaped_quote_char(self) -> None:
        tokens = tokenize("'\\''")
        self.assertEqual(token_types(tokens), [TOKEN_CHAR])
        self.assertEqual(token_texts(tokens)[0], "'\\''")

    def test_uppercase_char(self) -> None:
        tokens = tokenize("'A'")
        self.assertEqual(token_types(tokens), [TOKEN_CHAR])

    def test_unclosed_single_quote_is_punct(self) -> None:
        tokens = tokenize("'x\n")
        self.assertEqual(token_types(tokens), [TOKEN_PUNCT, TOKEN_IDENT, TOKEN_WS])
        self.assertEqual(token_texts(tokens)[0], "'")


class IdentifierTest(unittest.TestCase):
    def test_backtick_ident_with_spaces(self) -> None:
        tokens = tokenize("`should return error when empty`")
        self.assertEqual(token_types(tokens), [TOKEN_IDENT])
        self.assertEqual(token_texts(tokens)[0], "`should return error when empty`")

    def test_unicode_ident_built_with_chr(self) -> None:
        unicode_letter = chr(0xF1)
        tokens = tokenize("an" + unicode_letter + "o")
        self.assertEqual(token_types(tokens), [TOKEN_IDENT])
        self.assertEqual(token_texts(tokens)[0], "an" + unicode_letter + "o")

    def test_at_inject_is_punct_plus_ident(self) -> None:
        tokens = tokenize("@Inject")
        self.assertEqual(token_types(tokens), [TOKEN_PUNCT, TOKEN_IDENT])
        self.assertEqual(token_texts(tokens)[0], "@")
        self.assertEqual(token_texts(tokens)[1], "Inject")

    def test_colon_colon_class_java(self) -> None:
        tokens = tokenize("::class.java")
        self.assertEqual(token_types(tokens), [TOKEN_PUNCT, TOKEN_PUNCT, TOKEN_IDENT, TOKEN_PUNCT, TOKEN_IDENT])
        self.assertEqual(token_texts(tokens), [":", ":", "class", ".", "java"])


class NumberTest(unittest.TestCase):
    def test_long_with_underscores(self) -> None:
        tokens = tokenize("1_000L")
        self.assertEqual(token_types(tokens), [TOKEN_NUMBER])
        self.assertEqual(token_texts(tokens)[0], "1_000L")

    def test_hexadecimal(self) -> None:
        tokens = tokenize("0xFF")
        self.assertEqual(token_types(tokens), [TOKEN_NUMBER])

    def test_binary(self) -> None:
        tokens = tokenize("0b101")
        self.assertEqual(token_types(tokens), [TOKEN_NUMBER])

    def test_float_suffix(self) -> None:
        tokens = tokenize("1.5f")
        self.assertEqual(token_types(tokens), [TOKEN_NUMBER])

    def test_exponent(self) -> None:
        tokens = tokenize("1e3")
        self.assertEqual(token_types(tokens), [TOKEN_NUMBER])

    def test_member_access_on_number(self) -> None:
        tokens = tokenize("1.toString()")
        self.assertEqual(
            token_types(tokens),
            [TOKEN_NUMBER, TOKEN_PUNCT, TOKEN_IDENT, TOKEN_PUNCT, TOKEN_PUNCT],
        )
        self.assertEqual(token_texts(tokens), ["1", ".", "toString", "(", ")"])

    def test_dot_then_digit_does_not_break(self) -> None:
        tokens = tokenize("x.1")
        self.assertEqual(token_types(tokens), [TOKEN_IDENT, TOKEN_PUNCT, TOKEN_NUMBER])
        self.assertEqual(token_texts(tokens), ["x", ".", "1"])


class RawStringTest(unittest.TestCase):
    def test_multiline_raw_with_loose_quotes(self) -> None:
        source = '"""a "b" c\nd "e" f"""'
        tokens = tokenize(source)
        self.assertEqual(token_types(tokens), [TOKEN_STRING])
        self.assertEqual(token_texts(tokens)[0], source)

    def test_raw_with_template_containing_quotes(self) -> None:
        source = '"""x ${if (a) "s" else "n"} y"""'
        tokens = tokenize(source)
        self.assertEqual(token_types(tokens), [TOKEN_STRING])
        self.assertEqual(token_texts(tokens)[0], source)


if __name__ == "__main__":
    unittest.main()
