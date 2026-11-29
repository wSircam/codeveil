"""Lossless lexer for Kotlin fragments.

Token types: WS, COMMENT, STRING, CHAR, IDENT, NUMBER, PUNCT.

Invariant: "".join(t.text for t in tokenize(s)) == s for ANY s, even
invalid. Whatever is not recognized is emitted as a one-character PUNCT.
It never raises.
"""

from __future__ import annotations

from dataclasses import dataclass

TOKEN_WS = "WS"
TOKEN_COMMENT = "COMMENT"
TOKEN_STRING = "STRING"
TOKEN_CHAR = "CHAR"
TOKEN_IDENT = "IDENT"
TOKEN_NUMBER = "NUMBER"
TOKEN_PUNCT = "PUNCT"

WS_CHARS = " \t\n\r"
HEX_DIGITS = "0123456789abcdefABCDEF_"
BINARY_DIGITS = "01_"
NUMBER_SUFFIXES = "LuUfF"


@dataclass(frozen=True)
class Token:
    """A lexer token: type and exact text of the original."""

    type: str
    text: str


def tokenize(source: str) -> list:
    """Tokenize source losslessly and without raising."""
    tokens = []
    position = 0
    length = len(source)
    while position < length:
        token, position = _next_token(source, position)
        tokens.append(token)
    return tokens


def _next_token(source: str, position: int):
    """Produce the token starting at position and the next position."""
    char = source[position]
    if char in WS_CHARS:
        end = _skip_whitespace(source, position)
        return Token(TOKEN_WS, source[position:end]), end
    if source.startswith("//", position):
        end = _skip_line_comment(source, position)
        return Token(TOKEN_COMMENT, source[position:end]), end
    if source.startswith("/*", position):
        end = _skip_block_comment(source, position)
        return Token(TOKEN_COMMENT, source[position:end]), end
    if char == '"':
        end = _skip_string(source, position)
        return Token(TOKEN_STRING, source[position:end]), end
    if char == "'":
        end = _skip_char_literal(source, position)
        if end is None:
            return Token(TOKEN_PUNCT, char), position + 1
        return Token(TOKEN_CHAR, source[position:end]), end
    if char == "`":
        end = _skip_backtick_ident(source, position)
        if end is None:
            return Token(TOKEN_PUNCT, char), position + 1
        return Token(TOKEN_IDENT, source[position:end]), end
    if char.isalpha() or char == "_":
        end = _skip_identifier(source, position)
        return Token(TOKEN_IDENT, source[position:end]), end
    if char.isdigit():
        end = _skip_number(source, position)
        return Token(TOKEN_NUMBER, source[position:end]), end
    return Token(TOKEN_PUNCT, char), position + 1


def _skip_whitespace(source: str, start: int) -> int:
    length = len(source)
    position = start
    while position < length and source[position] in WS_CHARS:
        position += 1
    return position


def _skip_line_comment(source: str, start: int) -> int:
    """The comment runs up to the line break (not including it)."""
    end = source.find("\n", start + 2)
    if end == -1:
        return len(source)
    return end


def _skip_block_comment(source: str, start: int) -> int:
    """Nested block comment; unterminated it runs to the end."""
    length = len(source)
    depth = 1
    position = start + 2
    while position < length and depth > 0:
        if source.startswith("/*", position):
            depth += 1
            position += 2
        elif source.startswith("*/", position):
            depth -= 1
            position += 2
        else:
            position += 1
    return position


def _skip_string(source: str, start: int) -> int:
    """Dispatch between a normal string and a raw string."""
    if source.startswith('"""', start):
        return _skip_raw_string(source, start)
    return _skip_normal_string(source, start)


def _skip_normal_string(source: str, start: int) -> int:
    """Normal string: does not cross a line break except inside ${ }."""
    length = len(source)
    position = start + 1
    while position < length:
        char = source[position]
        if char == "\\":
            if position + 1 < length and source[position + 1] != "\n":
                position += 2
            else:
                return position
        elif char == '"':
            return position + 1
        elif char == "$" and source.startswith("${", position):
            position = _skip_template(source, position + 2)
        elif char == "\n":
            return position
        else:
            position += 1
    return length


def _skip_raw_string(source: str, start: int) -> int:
    """Raw string: up to the next \"\"\" outside ${ }; the closing takes
    all the extra consecutive quotes."""
    length = len(source)
    position = start + 3
    while position < length:
        if source.startswith("${", position):
            position = _skip_template(source, position + 2)
        elif source.startswith('"""', position):
            end = position
            while end < length and source[end] == '"':
                end += 1
            return end
        else:
            position += 1
    return length


def _skip_template(source: str, start: int) -> int:
    """start points right after "${". Counts braces and skips nested
    literals. Returns the position after the closing brace, or the end of
    the text if it never closes."""
    length = len(source)
    depth = 1
    position = start
    while position < length:
        char = source[position]
        if char == "{":
            depth += 1
            position += 1
        elif char == "}":
            depth -= 1
            position += 1
            if depth == 0:
                return position
        elif char == '"':
            position = _skip_string(source, position)
        elif char == "'":
            end = _skip_char_literal(source, position)
            position = end if end is not None else position + 1
        else:
            position += 1
    return length


def _skip_char_literal(source: str, start: int):
    """Return the position after the CHAR, or None if it does not close on
    the same line."""
    length = len(source)
    if start + 1 >= length:
        return None
    if source[start + 1] == "'":
        return None
    if source[start + 1] == "\\":
        if start + 3 < length and source[start + 2] != "\n" and source[start + 3] == "'":
            return start + 4
        return None
    if start + 2 < length and source[start + 2] == "'":
        return start + 3
    return None


def _skip_backtick_ident(source: str, start: int):
    """IDENT between backticks, without line breaks. None if it does not close."""
    length = len(source)
    position = start + 1
    while position < length:
        char = source[position]
        if char == "`":
            return position + 1
        if char == "\n":
            return None
        position += 1
    return None


def _skip_identifier(source: str, start: int) -> int:
    length = len(source)
    position = start + 1
    while position < length and (source[position].isalnum() or source[position] == "_"):
        position += 1
    return position


def _skip_number(source: str, start: int) -> int:
    length = len(source)
    position = start
    if source[position] == "0" and position + 1 < length and source[position + 1] in "xX":
        position = _skip_digits_of(source, position + 2, HEX_DIGITS)
        return _skip_number_suffix(source, position)
    if source[position] == "0" and position + 1 < length and source[position + 1] in "bB":
        position = _skip_digits_of(source, position + 2, BINARY_DIGITS)
        return _skip_number_suffix(source, position)
    while position < length and (source[position].isdigit() or source[position] == "_"):
        position += 1
    if (
        position + 1 < length
        and source[position] == "."
        and source[position + 1].isdigit()
    ):
        position += 1
        while position < length and (
            source[position].isdigit() or source[position] == "_"
        ):
            position += 1
    position = _skip_exponent(source, position)
    return _skip_number_suffix(source, position)


def _skip_digits_of(source: str, start: int, allowed: str) -> int:
    length = len(source)
    position = start
    while position < length and source[position] in allowed:
        position += 1
    return position


def _skip_exponent(source: str, position: int) -> int:
    length = len(source)
    if position >= length or source[position] not in "eE":
        return position
    cursor = position + 1
    if cursor < length and source[cursor] in "+-":
        cursor += 1
    if cursor < length and source[cursor].isdigit():
        while cursor < length and source[cursor].isdigit():
            cursor += 1
        return cursor
    return position


def _skip_number_suffix(source: str, position: int) -> int:
    length = len(source)
    while position < length and source[position] in NUMBER_SUFFIXES:
        position += 1
    return position
