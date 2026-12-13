"""Syntax highlighting of code blocks: ranges and their kind, no markup.

highlight(code, language_id) runs the language's own lossless lexer (the
same one the obfuscation uses) and returns [(start, length, kind)] over the
code, with kind one of KINDS. The UI maps each kind to a theme color. No
language (or an unknown one) gives no ranges. Never raises.

Rules, all heuristic (a wrong color breaks nothing):
- COMMENT, STRING / CHAR, NUMBER tokens keep their kind;
- an IDENT in the language's keywords.txt is a keyword;
- an IDENT right after "@" is an annotation;
- an IDENT starting with NEW_ (a name the AI invented) is "new";
- an IDENT followed by "(" is a function, one starting with an uppercase
  letter is a type;
- in XML, tag and attribute names are keywords, quoted values strings.
"""

from __future__ import annotations

import os
from functools import lru_cache

from .. import languages

KINDS = ("keyword", "string", "comment", "number", "type", "function", "annotation", "new")
MAX_HIGHLIGHT_CHARS = 300_000

_DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "base")


@lru_cache(maxsize=None)
def _keywords(language_id: str) -> frozenset:
    language = languages.by_id(language_id)
    if language is None:
        return frozenset()
    for category, source in language.lists:
        if category == "keywords" and isinstance(source, str):
            path = os.path.join(_DATA, language.data_dir, source)
            try:
                with open(path, encoding="utf-8") as handle:
                    return frozenset(
                        line.strip() for line in handle
                        if line.strip() and not line.lstrip().startswith("#"))
            except OSError:
                return frozenset()
    return frozenset()


def highlight(code: str, language_id: str) -> list:
    """[(start, length, kind)] of ``code`` in that language (see the module
    docstring); [] when there is no language or the code is too long."""
    try:
        return _highlight(str(code or ""), str(language_id or ""))
    except Exception:
        return []


def _highlight(code: str, language_id: str) -> list:
    language = languages.by_id(language_id)
    if language is None or not code or len(code) > MAX_HIGHLIGHT_CHARS:
        return []
    tokens = language.tokenize(code)
    keywords = _keywords(language.id)
    xml = language.id == "xml"
    ranges = []
    position = 0
    significant = [i for i, t in enumerate(tokens) if t.type not in ("WS", "COMMENT")]
    following = {}
    for a, b in zip(significant, significant[1:]):
        following[a] = tokens[b]
    previous = {}
    for a, b in zip(significant, significant[1:]):
        previous[b] = tokens[a]
    for index, token in enumerate(tokens):
        kind = _kind(token, following.get(index), previous.get(index), keywords, xml)
        if kind:
            ranges.append((position, len(token.text), kind))
        position += len(token.text)
    return ranges


def _kind(token, after, before, keywords, xml):
    kind = token.type
    if kind == "COMMENT":
        return "comment"
    if kind in ("STRING", "CHAR"):
        return "string"
    if kind == "NUMBER":
        return "number"
    if kind != "IDENT":
        return ""
    text = token.text
    if xml:
        return "keyword"
    if before is not None and before.type == "PUNCT" and before.text == "@":
        return "annotation"
    if text.startswith("NEW_"):
        return "new"
    if text in keywords:
        return "keyword"
    if after is not None and after.type == "PUNCT" and after.text == "(":
        return "type" if text[:1].isupper() else "function"
    if text[:1].isupper():
        return "type"
    return ""
