"""Splits a string literal into its literal text and its interpolations.

Restore needs it: an AI that writes a new string with an interpolation
("x=$prop1", "x=\\(prop1)") puts aliases inside the literal, and those
aliases are code, not text. `split(literal, language)` returns the parts
of the literal in order, each one (kind, text):

- "text": literal text (delimiters, escapes and plain characters);
- "name": the name of a simple template, without its "$" (Kotlin and
  Groovy "$name"; Groovy also "$name.field.other", returned whole);
- "expr": the expression of a delimited template, without its
  delimiters (Kotlin and Groovy "${...}", Swift "\\(...)" and, in a raw
  string with N hash marks, "\\#...#(...)").

Joining the texts of the parts, with "$" before a name and the
delimiters around an expression, gives back the literal. Languages
without interpolation (Java, XML) and literals that do not interpolate
(Groovy single quotes) come back as one "text" part.

The end of a delimited template is found with the language's own lexer,
so a nested string ("${m["}"]}", "\\(f(")"))") does not end it early. An
unterminated template is kept as text.
"""

from __future__ import annotations

import re

from .lexer import TOKEN_PUNCT

# Languages whose strings interpolate, and how.
DOLLAR = ("kotlin", "groovy")
BACKSLASH = ("swift",)

_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_DOTTED_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")


def _closing(text: str, start: int, language, opener: str, closer: str):
    """Index of the closer that ends the template whose body starts at
    `start` (depth 1), or None when it is not closed."""
    depth = 1
    position = start
    for token in language.tokenize(text[start:]):
        if token.type == TOKEN_PUNCT:
            if token.text == opener:
                depth += 1
            elif token.text == closer:
                depth -= 1
                if depth == 0:
                    return position
        position += len(token.text)
    return None


def _push(parts: list, kind: str, text: str) -> None:
    if not text:
        return
    if kind == "text" and parts and parts[-1][0] == "text":
        parts[-1] = ("text", parts[-1][1] + text)
    else:
        parts.append((kind, text))


def _split_dollar(literal: str, language, dotted: bool) -> list:
    raw = literal.startswith('"""')  # Kotlin raw strings have no escapes
    escapes = not raw or language.id == "groovy"
    parts = []
    index = 0
    text_start = 0
    length = len(literal)
    while index < length:
        char = literal[index]
        if char == "\\" and escapes:
            index += 2
            continue
        if char != "$" or index + 1 >= length:
            index += 1
            continue
        after = literal[index + 1]
        if after == "{":
            end = _closing(literal, index + 2, language, "{", "}")
            if end is None or end >= length:
                index += 1
                continue
            _push(parts, "text", literal[text_start:index + 2])
            _push(parts, "expr", literal[index + 2:end])
            text_start = index = end
            continue
        match = (_DOTTED_RE if dotted else _NAME_RE).match(literal, index + 1)
        if match is None:
            index += 1
            continue
        end = match.end()
        _push(parts, "text", literal[text_start:index + 1])
        _push(parts, "name", match.group(0))
        text_start = index = end
    _push(parts, "text", literal[text_start:])
    return parts


def _split_swift(literal: str, language) -> list:
    hashes = len(literal) - len(literal.lstrip("#"))
    marker = "\\" + "#" * hashes
    parts = []
    index = 0
    text_start = 0
    length = len(literal)
    while index < length:
        if not literal.startswith(marker, index):
            index += 1
            continue
        after = index + len(marker)
        if after < length and literal[after] == "(":
            end = _closing(literal, after + 1, language, "(", ")")
            if end is None or end >= length:
                index = after
                continue
            _push(parts, "text", literal[text_start:after + 1])
            _push(parts, "expr", literal[after + 1:end])
            text_start = index = end
            continue
        # Any other escape: skip the escaped character (\\ included).
        index = after + 1
    _push(parts, "text", literal[text_start:])
    return parts


def split(literal: str, language) -> list:
    """Parts of a string literal (see the module docstring)."""
    language_id = getattr(language, "id", "")
    if language_id in DOLLAR and literal.startswith('"'):
        return _split_dollar(literal, language, dotted=language_id == "groovy")
    if language_id in BACKSLASH and literal.lstrip("#").startswith('"'):
        return _split_swift(literal, language)
    return [("text", literal)] if literal else []
