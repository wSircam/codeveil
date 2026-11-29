"""Lossless lexer for Swift fragments.

Same token types as the Kotlin lexer except CHAR, which Swift does not
have (the single quote is PUNCT). Own rules:

- `//` comments up to the end of the line and nested `/* */` comments.
- Regular STRING `"..."` with escapes; `\\( ... )` is an interpolation:
  it counts parentheses and skips nested literals. It does not cross a
  line break except inside the interpolation.
- Multiline STRING `\"\"\"...\"\"\"` up to the next closing outside an
  interpolation.
- Raw STRING `#"..."#` (with N hash marks, also multiline): the closing
  carries the same N hash marks; the escape and the interpolation
  become `\\#` and `\\#(`.
- A `#` that does not open a raw string is PUNCT (`#if`, `#available`,
  `#selector`: PUNCT plus IDENT). `@` is PUNCT too.
- IDENT with full backticks (`` `default` ``), without line breaks.
- NUMBER: decimal with `_`, fraction, exponent; `0x` (with hexadecimal
  float `0x1.8p3`), `0o` and `0b`. No suffixes.

Invariant: "".join(t.text for t in tokenize(s)) == s for ANY s.
It never raises.
"""

from __future__ import annotations

from ..core.lexer import (
    BINARY_DIGITS,
    HEX_DIGITS,
    TOKEN_COMMENT,
    TOKEN_IDENT,
    TOKEN_NUMBER,
    TOKEN_PUNCT,
    TOKEN_STRING,
    TOKEN_WS,
    WS_CHARS,
    Token,
    _skip_backtick_ident,
    _skip_block_comment,
    _skip_digits_of,
    _skip_exponent,
    _skip_identifier,
    _skip_line_comment,
    _skip_whitespace,
)

OCTAL_DIGITS = "01234567_"
HEX_ONLY = "0123456789abcdefABCDEF"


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
    if char == '"' or (char == "#" and _raw_hashes(source, position)):
        end = _skip_string(source, position)
        return Token(TOKEN_STRING, source[position:end]), end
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


def _raw_hashes(source: str, start: int) -> int:
    """Number of # that open a raw string at start (0 if none)."""
    position = start
    length = len(source)
    while position < length and source[position] == "#":
        position += 1
    if position < length and source[position] == '"':
        return position - start
    return 0


def _skip_string(source: str, start: int) -> int:
    """Dispatch between regular, multiline and raw strings."""
    hashes = _raw_hashes(source, start) if source[start] == "#" else 0
    position = start + hashes
    if source.startswith('"""', position):
        return _skip_multiline(source, position + 3, hashes)
    return _skip_single_line(source, position + 1, hashes)


def _skip_single_line(source: str, position: int, hashes: int) -> int:
    """Single-line string: does not cross a line break except in \\( )."""
    length = len(source)
    closing = '"' + "#" * hashes
    escape = "\\" + "#" * hashes
    while position < length:
        if source.startswith(escape, position):
            after = position + len(escape)
            if after < length and source[after] == "(":
                position = _skip_interpolation(source, after + 1)
            elif after < length and source[after] != "\n":
                position = after + 1
            else:
                return position
        elif source.startswith(closing, position):
            return position + len(closing)
        elif source[position] == "\n":
            return position
        else:
            position += 1
    return length


def _skip_multiline(source: str, position: int, hashes: int) -> int:
    """Multiline string: up to the closing outside an interpolation."""
    length = len(source)
    closing = '"""' + "#" * hashes
    escape = "\\" + "#" * hashes
    while position < length:
        if source.startswith(escape, position):
            after = position + len(escape)
            if after < length and source[after] == "(":
                position = _skip_interpolation(source, after + 1)
            else:
                position = min(after + 1, length)
        elif source.startswith(closing, position):
            return position + len(closing)
        else:
            position += 1
    return length


def _skip_interpolation(source: str, start: int) -> int:
    """start points right after "\\(". Counts parentheses and skips
    nested strings. Returns the position after the closing parenthesis,
    or the end of the text if it never closes."""
    length = len(source)
    depth = 1
    position = start
    while position < length:
        char = source[position]
        if char == "(":
            depth += 1
            position += 1
        elif char == ")":
            depth -= 1
            position += 1
            if depth == 0:
                return position
        elif char == '"' or (char == "#" and _raw_hashes(source, position)):
            position = _skip_string(source, position)
        else:
            position += 1
    return length


def _skip_number(source: str, start: int) -> int:
    """Swift number: decimal, hexadecimal (with float), octal or binary."""
    length = len(source)
    prefix = source[start + 1] if start + 1 < length else ""
    if source[start] == "0" and prefix in ("x", "X"):
        position = _skip_digits_of(source, start + 2, HEX_DIGITS)
        return _skip_hex_float(source, position)
    if source[start] == "0" and prefix in ("o", "O"):
        return _skip_digits_of(source, start + 2, OCTAL_DIGITS)
    if source[start] == "0" and prefix in ("b", "B"):
        return _skip_digits_of(source, start + 2, BINARY_DIGITS)
    position = start
    while position < length and (source[position].isdigit() or source[position] == "_"):
        position += 1
    if position + 1 < length and source[position] == "." and source[position + 1].isdigit():
        position += 1
        while position < length and (source[position].isdigit() or source[position] == "_"):
            position += 1
    return _skip_exponent(source, position)


def _skip_hex_float(source: str, position: int) -> int:
    """Fraction and p exponent of a hexadecimal float (0x1.8p3).

    The fraction is only taken if the p exponent follows, so that
    0xFF.description does not swallow the d.
    """
    length = len(source)
    cursor = position
    if cursor + 1 < length and source[cursor] == "." and source[cursor + 1] in HEX_ONLY:
        cursor = _skip_digits_of(source, cursor + 1, HEX_DIGITS)
    if cursor >= length or source[cursor] not in "pP":
        return position
    exponent = cursor + 1
    if exponent < length and source[exponent] in "+-":
        exponent += 1
    if exponent < length and source[exponent].isdigit():
        while exponent < length and source[exponent].isdigit():
            exponent += 1
        return exponent
    return position
