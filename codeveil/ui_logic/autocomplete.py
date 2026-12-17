"""Autocomplete of code names in the message box.

The prompt is obfuscated by exact names: "retrieve desk info" is neither
aliased nor understood by the AI, and its plain words may reveal the real
name. While the user types, the composer suggests the real names of the
open chat (its map, see chat_view "names") and of the snippets attached to
the draft, so the exact name goes into the message.

Matching ignores case, spaces, "_" and "-" (normalized forms). Ranks:
prefix, then word starts ("rdi" for retrieveDeskInfo), then subsequence
(same first letter, so prose words do not open the list everywhere);
ties keep the order of the names given (most recent first). Local only:
nothing here leaves the machine.
"""

from __future__ import annotations

import re

from ..core.lexer import TOKEN_IDENT, TOKEN_PUNCT, tokenize
from ..core.symbols import KIND_PKG, PRIORITY_PROP, scan_symbols
from ..languages.swift.lexer import tokenize as swift_tokenize
from ..languages.swift.symbols import scan_symbols as swift_scan_symbols

# Shortest normalized query that opens the list.
MIN_QUERY = 3
# Shortest normalized query that may match by subsequence (noisy below).
MIN_SUBSEQUENCE = 4
# Words before the caret tried as one query ("retrieve desk info").
MAX_WORDS = 4
# Suggestions shown at most.
MAX_ITEMS = 6
# Names shorter than this are not worth suggesting.
MIN_NAME = 4

RANK_PREFIX = 0
RANK_WORD_STARTS = 1
RANK_SUBSEQUENCE = 2

_SEPARATORS_RE = re.compile(r"[\s_\-]+")
_WORD_CHAR_RE = re.compile(r"[A-Za-z0-9_\-]")
_HUMP_RE = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")


def normalize(text: str) -> str:
    """Lowercase without spaces, "_" and "-"."""
    return _SEPARATORS_RE.sub("", str(text or "")).lower()


def word_starts(name: str) -> str:
    """First letter of every word of a name, lowercase
    (retrieveDeskInfo -> rdi, SHOP_ITEM_ID -> sii)."""
    return "".join(part[0] for part in _HUMP_RE.findall(name or "")).lower()


def _is_subsequence(query: str, text: str) -> bool:
    position = 0
    for char in query:
        position = text.find(char, position) + 1
        if position == 0:
            return False
    return True


def rank(query: str, name: str, typed: str = ""):
    """Rank of a name for a normalized query (typed: the raw text); None
    if it does not match or the name is already typed as it is."""
    if typed == name:
        return None
    normal = normalize(name)
    if normal.startswith(query):
        return RANK_PREFIX
    if word_starts(name).startswith(query):
        return RANK_WORD_STARTS
    if (len(query) >= MIN_SUBSEQUENCE and query[0] == normal[0]
            and _is_subsequence(query, normal)):
        return RANK_SUBSEQUENCE
    return None


def query_starts(text: str, caret: int) -> list:
    """Start offsets of the queries that end at the caret, longest first:
    the last 1 to MAX_WORDS words, words separated by single spaces. Empty
    when the caret is not at the end of a word."""
    caret = max(0, min(int(caret), len(text)))
    if caret == 0 or not _WORD_CHAR_RE.match(text[caret - 1]):
        return []
    if caret < len(text) and _WORD_CHAR_RE.match(text[caret]):
        return []  # in the middle of a word
    starts = []
    position = caret
    for _ in range(MAX_WORDS):
        start = position
        while start > 0 and _WORD_CHAR_RE.match(text[start - 1]):
            start -= 1
        if start == position:
            break
        starts.append(start)
        if start < 2 or text[start - 1] != " " or not _WORD_CHAR_RE.match(text[start - 2]):
            break
        position = start - 1
    return list(reversed(starts))


def suggest(text: str, caret: int, names, limit: int = MAX_ITEMS) -> dict:
    """{"start", "items"}: the names that complete the text before the
    caret, and where the typed query starts (it is replaced by the name).
    The longest query with matches wins. No match: items is empty."""
    text = str(text or "")
    names = [name for name in dict.fromkeys(names or ()) if len(name) >= MIN_NAME]
    for start in query_starts(text, caret):
        typed = text[start:caret]
        query = normalize(typed)
        if len(query) < MIN_QUERY:
            continue
        ranked = []
        for order, name in enumerate(names):
            found = rank(query, name, typed)
            if found is not None:
                ranked.append((found, order, name))
        if ranked:
            ranked.sort()
            return {"start": start, "items": [name for _, _, name in ranked[:limit]]}
    return {"start": -1, "items": []}


def names_in_code(code: str, language_id: str = "kotlin") -> list:
    """Declared names, properties and parameters of a snippet
    (Kotlin/Java/Groovy-like code, or Swift with language_id "swift"), in
    order of appearance, without packages. Never raises."""
    try:
        if language_id == "swift":
            tokens = swift_tokenize(code or "")
            symbols = swift_scan_symbols(tokens)
        else:
            tokens = tokenize(code or "")
            symbols = scan_symbols(tokens)
    except Exception:
        return []
    significant = [t for t in tokens if t.type not in ("WS", "COMMENT")]
    names = []
    for index, token in enumerate(significant):
        if token.type != TOKEN_IDENT:
            continue
        name = token.text.strip("`")
        entry = symbols.get(name)
        if not entry or entry[1] == KIND_PKG:
            continue
        if entry[0] >= PRIORITY_PROP or _is_parameter(significant, index):
            names.append(name)
    return list(dict.fromkeys(names))


def _punct(token, text: str) -> bool:
    return token is not None and token.type == TOKEN_PUNCT and token.text == text


def _is_parameter(significant: list, index: int) -> bool:
    """True for a parameter name in a declaration's list: Kotlin/Swift
    "(name: Type" / ", name: Type", Swift with a label "(for name: Type" /
    "(_ name: Type", Java "Type name," / "Type name)"."""
    before = significant[index - 1] if index > 0 else None
    after = significant[index + 1] if index + 1 < len(significant) else None
    opener = before
    if before is not None and before.type == TOKEN_IDENT and index > 1:
        opener = significant[index - 2]  # Swift argument label
    if (_punct(opener, "(") or _punct(opener, ",")) and _punct(after, ":"):
        # Kotlin; a "::" reference is two ":" in a row, not a type.
        after_next = significant[index + 2] if index + 2 < len(significant) else None
        return not _punct(after_next, ":")
    if _punct(after, ",") or _punct(after, ")"):
        # Java: the previous token is the type (a name, or the end of
        # "List<T>" / "int[]").
        return before is not None and (
            before.type == TOKEN_IDENT or _punct(before, ">") or _punct(before, "]"))
    return False
