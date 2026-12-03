"""Restoration of an XML block.

Token by token with the XML lexer:
- STRING or TEXT that is exactly STR_n -> the original text (without the
  quotes of the literal; an attribute value keeps its quotes).
- CDATA with STR_n -> the original CDATA.
- Everything else (tag and attribute names, values such as
  @+id/res_id_1 or .pkg2.Cls3) is restored word by word: symbol
  aliases, resource aliases (with the dotted form of styles), terms and
  STR_n. NEW_ names stay as they are and are counted; an unknown alias
  goes to unknown_aliases and a suspicious compound to suspicious.
- Kept comments: as in Kotlin.
"""

from __future__ import annotations

import re

from ..android.code import restore_table
from ..core.lexer import TOKEN_COMMENT, TOKEN_IDENT, TOKEN_STRING
from ..core.restore import (
    INCOMPLETE_COMMENTS,
    NEW_PREFIX,
    WORD_RE,
    RestoreResult,
    _add_once,
    _alias_shape,
    _by_lower,
    _embedded_index,
    _normalize,
    _restore_comment,
)
from .xml_lexer import TOKEN_CDATA, TOKEN_TEXT, tokenize

STR_RE = re.compile(r"^STR_\d+$")
CDATA_OPEN = "<![CDATA["
CDATA_CLOSE = "]]>"


class _Tables:
    def __init__(self, mapping):
        self.by_word = {}
        for name in sorted(mapping.symbols):
            self.by_word[mapping.symbols[name]["alias"]] = name
        terms = {alias: term for term, alias in sorted(mapping.terms.items())}
        self.by_word.update(terms)
        for alias, original in restore_table(mapping, xml=True).items():
            self.by_word.setdefault(alias, original)
        self.strings = dict(mapping.strings)
        self.index = _embedded_index(_by_lower(self.by_word, {}))


def _word(word, tables, result, line) -> str:
    if word in tables.by_word:
        result.note_restored(word)
        return tables.by_word[word]
    if word.startswith(NEW_PREFIX):
        result.new_names[word] = result.new_names.get(word, 0) + 1
        return word
    if STR_RE.match(word):
        literal = tables.strings.get(word)
        if literal is None:
            _add_once(result.unknown_aliases, word)
            return word
        result.note_restored(word)
        return _body(literal)
    if _alias_shape(word) is not None:
        _add_once(result.unknown_aliases, word)
        return word
    hit = tables.index.lookup(word)
    if hit is not None:
        _, original, start, end = hit
        result.suspicious.append({
            "token": word,
            "suggestion": word[:start] + original + word[end:],
            "where": line,
        })
    return word


def _words(text, tables, result, line) -> str:
    return WORD_RE.sub(lambda m: _word(m.group(0), tables, result, line), text)


def _body(literal: str) -> str:
    """Text of a STR literal stored with double quotes."""
    if len(literal) >= 2 and literal[0] == literal[-1] and literal[0] in "\"'":
        return literal[1:-1]
    return literal


def _string(text, tables, result, line) -> str:
    quote = text[:1]
    closed = len(text) >= 2 and text.endswith(quote)
    body = text[1:-1] if closed else text[1:]
    if STR_RE.match(body):
        new = _word(body, tables, result, line)
    else:
        new = _words(body, tables, result, line)
    return quote + new + (quote if closed else "")


def _cdata(text, tables, result, line) -> str:
    closed = text.endswith(CDATA_CLOSE) and len(text) >= len(CDATA_OPEN) + 3
    body = text[len(CDATA_OPEN):-len(CDATA_CLOSE)] if closed else text[len(CDATA_OPEN):]
    if not STR_RE.match(body):
        return text
    return CDATA_OPEN + _word(body, tables, result, line) + (CDATA_CLOSE if closed else "")


def _incomplete(text: str, warnings: list) -> None:
    """Incomplete code warnings using XML comments."""
    for number, line in enumerate(text.split("\n"), 1):
        stripped = line.strip()
        if stripped == "...":
            _add_once(warnings, "incomplete code (line %d): ..." % number)
        elif stripped.startswith("<!--") and stripped.endswith("-->"):
            if stripped[4:-3].strip() in INCOMPLETE_COMMENTS:
                _add_once(
                    warnings,
                    "incomplete code (line %d): omitted code comment" % number,
                )


def restore(text: str, mapping) -> RestoreResult:
    """Restore an XML block from the AI (never raises because of its content)."""
    result = RestoreResult()
    if not text:
        return result
    tables = _Tables(mapping)
    out = []
    line = 1
    for token in tokenize(_normalize(text)):
        token_type = token.type
        if token_type == TOKEN_STRING:
            out.append(_string(token.text, tables, result, line))
        elif token_type in (TOKEN_IDENT, TOKEN_TEXT):
            out.append(_words(token.text, tables, result, line))
        elif token_type == TOKEN_CDATA:
            out.append(_cdata(token.text, tables, result, line))
        elif token_type == TOKEN_COMMENT:
            out.append(_restore_comment(token.text, tables.by_word, tables.strings, result))
        else:
            out.append(token.text)
        line += token.text.count("\n")
    result.text = "".join(out)
    _incomplete(result.text, result.warnings)
    return result
