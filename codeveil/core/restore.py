"""Restoration and deobfuscation: restore_code, restore_plain,
restore_prose and restore_filename.

restore_code tokenizes the AI text and restores token by token: symbol
aliases -> original name (with backticks if it is not a simple
identifier), STR_n strings -> whole original literal, kept comments by
whole words. NEW_ names are counted and stay as they are; a name with the
shape of an alias that is not in the map goes to unknown_aliases; a
longer identifier that contains a known alias goes to suspicious with a
suggestion (it is not applied automatically). It never raises because of
the AI content and whitespace is kept exactly.

restore_plain is the language-neutral fallback for a code block whose
language is unknown: no lexer, whole-word aliases, quoted "STR_n" and
NEW_ counting only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .. import languages
from . import interpolation
from ..android import view_access
from ..android.code import restore_table
from .lexer import TOKEN_COMMENT, TOKEN_IDENT, TOKEN_STRING
from .mapping import Mapping, _alias_parse

NEW_PREFIX = "NEW_"
WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
FILE_ALIAS_RE = re.compile(r"File\d+")
FULL_STR_RE = re.compile(r'^"STR_\d+"$')
STR_INNER_RE = re.compile(r"\bSTR_\d+\b")
DUP_MARKER_RE = re.compile(r" #\d+$")
DUP_SUFFIX_RE = re.compile(r"__\d+$")
# A sensitive-term alias in any case (the AI may write TERM_1 as term_1,
# e.g. inside a URL it made up), also glued to the start or end of a name
# it invented (term_1Config, my_term_1). Not when a letter or digit comes
# right before it (xterm_1) or a digit right after it (TERM_12 is another).
TERM_ANY_CASE_RE = re.compile(r"(?<![A-Za-z0-9])[Tt][Ee][Rr][Mm]_(\d+)(?!\d)")
# Comments that reveal incomplete code. The Spanish phrases are what the
# AI writes when answering in Spanish.
INCOMPLETE_COMMENTS = frozenset(("...", "rest unchanged", "existing code", "no changes"))

_alias_shape = _alias_parse


@dataclass
class RestoreResult:
    """Result of restore_code and restore_prose."""

    text: str = ""
    new_names: dict = field(default_factory=dict)
    unknown_aliases: list = field(default_factory=list)
    suspicious: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    def __post_init__(self):
        # Distinct known aliases restored (first-seen order), used to
        # score which language restores an unknown block best. Not a
        # dataclass field: it stays out of asdict and of the views.
        self.restored_aliases = []
        self._restored_seen = set()

    def note_restored(self, alias: str) -> None:
        """Record a known alias that was restored (once)."""
        if alias not in self._restored_seen:
            self._restored_seen.add(alias)
            self.restored_aliases.append(alias)


def _normalize(text: str) -> str:
    """Normalize line breaks to \\n."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _strip_backticks(text: str) -> str:
    """Remove the backticks at both ends of an IDENT."""
    if len(text) >= 2 and text.startswith("`") and text.endswith("`"):
        return text[1:-1]
    return text


def _add_once(items: list, value) -> None:
    """Add value if it is not there (first appearance order)."""
    if value not in items:
        items.append(value)


def _display(name: str) -> str:
    """Original name ready for code: backticks if it is not simple."""
    if IDENT_RE.match(name):
        return name
    return "`%s`" % name


def _alias_tables(mapping: Mapping):
    """alias -> original maps built once (deterministic)."""
    symbols = {}
    for name in sorted(mapping.symbols):
        symbols[mapping.symbols[name]["alias"]] = name
    terms = {}
    for term in sorted(mapping.terms):
        terms[mapping.terms[term]] = term
    # Network markers (URL_1, HOST_1...) go back to the value they hide.
    for value in sorted(getattr(mapping, "network", {}) or {}):
        terms[mapping.network[value]] = value
    # Android resources and their derived forms; empty without resources.
    for alias, original in restore_table(mapping).items():
        symbols.setdefault(alias, original)
    # Files without a symbol travel as File<n>.<ext>: File<n> in prose or a
    # comment ("File1.kt #2") goes back to the real file's stem.
    for original in sorted(mapping.files):
        stem, _ = languages.split_filename(DUP_MARKER_RE.sub("", mapping.files[original]))
        if FILE_ALIAS_RE.fullmatch(stem):
            real_stem, _ = languages.split_filename(original.replace("\\", "/").rsplit("/", 1)[-1])
            if real_stem:
                symbols.setdefault(stem, real_stem)
    strings = dict(mapping.strings)
    return symbols, terms, strings


def _by_lower(symbols: dict, terms: dict) -> dict:
    """Index lowercase alias -> (real alias, original name)."""
    by_lower = {}
    for alias, original in list(symbols.items()) + list(terms.items()):
        by_lower.setdefault(alias.lower(), (alias, original))
    return by_lower


def _file_original(mapping: Mapping, obfuscated: str):
    """Original name of an obfuscated file name; None if it is not there."""
    for original in sorted(mapping.files):
        if mapping.files[original] == obfuscated:
            return original
    return None


class _EmbeddedIndex:
    """Index of lowercase aliases to look for aliases inside a longer
    identifier. It is built once per map content.

    Fast path (all ASCII): an alternation regex discards at once the names
    that contain no alias, and those that do are resolved with str.find
    only over the aliases that appear. Slow path (some non-ASCII or empty
    key): the original search with re.finditer per alias. Both give the
    same result.
    """

    def __init__(self, items: tuple):
        self.by_lower = dict(items)
        self.keys = sorted(self.by_lower, key=lambda item: (-len(item), item))
        self.fast = bool(self.keys) and all(
            key and key.isascii() for key in self.keys
        )
        self.screen = None
        if self.fast:
            self.screen = re.compile(
                "|".join(re.escape(key) for key in self.keys), re.IGNORECASE
            )
        self.memo = {}

    def lookup(self, name: str):
        """(alias, original, start, end) of the longest candidate, or None."""
        if not self.keys:
            return None
        found = self.memo.get(name, False)
        if found is not False:
            return found
        if self.fast and name.isascii():
            found = self._lookup_fast(name)
        else:
            found = self._lookup_slow(name)
        if len(self.memo) >= _MEMO_LIMIT:
            self.memo.clear()
        self.memo[name] = found
        return found

    def _accept(self, name: str, key: str, start: int, end: int):
        """Result if the match meets the rules; None if it is discarded."""
        if end < len(name) and name[end].isdigit():
            return None
        if start == 0 and end == len(name):
            return None
        alias, original = self.by_lower[key]
        return alias, original, start, end

    def _lookup_fast(self, name: str):
        if self.screen.search(name) is None:
            return None
        lowered = name.lower()
        for key in self.keys:
            position = lowered.find(key)
            while position != -1:
                end = position + len(key)
                hit = self._accept(name, key, position, end)
                if hit is not None:
                    return hit
                position = lowered.find(key, end)
        return None

    def _lookup_slow(self, name: str):
        for key in self.keys:
            for match in re.finditer(re.escape(key), name, re.IGNORECASE):
                hit = self._accept(name, key, match.start(), match.end())
                if hit is not None:
                    return hit
        return None


_MEMO_LIMIT = 50000
_INDEX_CACHE = {}
_INDEX_CACHE_LIMIT = 8


def _embedded_index(by_lower: dict) -> _EmbeddedIndex:
    """Index cached by the content of by_lower."""
    key = tuple(by_lower.items())
    index = _INDEX_CACHE.get(key)
    if index is None:
        if len(_INDEX_CACHE) >= _INDEX_CACHE_LIMIT:
            _INDEX_CACHE.clear()
        index = _EmbeddedIndex(key)
        _INDEX_CACHE[key] = index
    return index


def _embedded_alias(name: str, by_lower: dict):
    """Look for a known alias as a substring of a longer identifier.
    Returns (alias, original, start, end) of the longest candidate whose
    match does not end in a digit (fn1 does not bite inside fn10); None
    if there is none."""
    return _embedded_index(by_lower).lookup(name)


def _android_form(name: str):
    """Form derived by a view access plugin: "alias" (resId3), "new"
    (NEWTvNotice, of NEW_tv_notice) or None. It only queries the plugins
    if the name starts like those forms."""
    if name[:3] not in ("NEW", "res", "Res") or name.startswith(NEW_PREFIX):
        return None
    return view_access.form(name)


def _restore_ident(token, by_word: dict, index, result, line: int) -> str:
    """IDENT rules: alias -> original, NEW_, unknown ones and suspicious
    compounds (and the derived forms of the view access plugins)."""
    name = _strip_backticks(token.text)
    if not name:
        return token.text
    if name in by_word:
        result.note_restored(name)
        return _display(by_word[name])
    if name.startswith(NEW_PREFIX):
        result.new_names[name] = result.new_names.get(name, 0) + 1
        return token.text
    term = _term_word(name, by_word)
    if term is not None:
        for match in TERM_ANY_CASE_RE.finditer(name):
            result.note_restored("TERM_" + match.group(1))
        return term
    android = _android_form(name)
    if android == "new":
        result.new_names[name] = result.new_names.get(name, 0) + 1
        return token.text
    if _alias_shape(name) is not None or android == "alias":
        _add_once(result.unknown_aliases, name)
        return token.text
    hit = index.lookup(name)
    if hit is not None:
        alias, original, start, end = hit
        result.suspicious.append(
            {
                "token": name,
                "suggestion": name[:start] + original + name[end:],
                "where": line,
            }
        )
    return token.text


def _restore_terms(text: str, terms: dict, result) -> str:
    """Sensitive-term aliases (TERM_n in any case) inside text that is
    otherwise kept as is (string literals): each becomes its term."""
    if "_" not in text:
        return text

    def repl(match):
        alias = "TERM_" + match.group(1)
        original = terms.get(alias)
        if original is None:
            return match.group(0)
        result.note_restored(alias)
        return original

    return TERM_ANY_CASE_RE.sub(repl, text)


def _term_word(word: str, by_word: dict):
    """The word with its TERM_n aliases (any case, also glued to the rest
    of an invented name: term_1Config) replaced by their terms; None when
    it holds none that the map knows."""
    if "_" not in word:
        return None
    found = []

    def repl(match):
        original = by_word.get("TERM_" + match.group(1))
        if original is None:
            return match.group(0)
        found.append(match.group(0))
        return original

    replaced = TERM_ANY_CASE_RE.sub(repl, word)
    return replaced if found else None


def _restore_string(token, strings: dict, result, language, terms=None,
                    tables=None, line: int = 1) -> str:
    """STRING rules: whole literal or inserted body; sensitive-term
    aliases inside the literal become their terms. With `tables` (the
    restore_code tables), the interpolations of a literal the AI wrote
    ("x=$prop1", "x=\\(fn1())") are restored as code."""

    def repl(match):
        alias = match.group(0)
        literal = strings.get(alias)
        if literal is None:
            _add_once(result.unknown_aliases, alias)
            return alias
        if literal.startswith('"""'):
            _add_once(
                result.warnings, "string restored inside another (raw literal)"
            )
        body = languages.string_body(literal)
        if language.interpolation.search(body):
            _add_once(
                result.warnings,
                "string restored inside another (interpolation)",
            )
        return body

    text = token.text
    if FULL_STR_RE.match(text):
        alias = text[1:-1]
        literal = strings.get(alias)
        if literal is None:
            _add_once(result.unknown_aliases, alias)
            return text
        result.note_restored(alias)
        return literal

    def literal_text(piece):
        if terms:
            piece = _restore_terms(piece, terms, result)
        if "STR_" not in piece:
            return piece
        return STR_INNER_RE.sub(repl, piece)

    if tables is None or not language.interpolation.search(text):
        return literal_text(text)
    out = []
    for kind, piece in interpolation.split(text, language):
        if kind == "text":
            out.append(literal_text(piece))
        elif kind == "expr":
            out.append(_restore_tokens(piece, language, tables, result, line))
        else:
            out.append(_template_name(piece, tables, result, line))
    return "".join(out)


def _template_name(path: str, tables, result, line: int) -> str:
    """Simple template "$name" (Groovy "$name.field"): each name of the
    path restored like an identifier. A real name that is not a simple
    identifier cannot follow a bare "$", so the template becomes "{...}"
    (the "$" is already in the text before it)."""
    by_word, index, _, _ = tables
    names = [
        _restore_ident(_Word(name), by_word, index, result, line)
        for name in path.split(".")
    ]
    if all(IDENT_RE.match(name) for name in names):
        return ".".join(names)
    return "{%s}" % ".".join(names)


@dataclass(frozen=True)
class _Word:
    """Stand-in for an IDENT token (_restore_ident only reads .text)."""

    text: str


def _restore_tokens(text: str, language, tables, result, line: int = 1) -> str:
    """Token-by-token restore of code (also an interpolation's expression)."""
    by_word, index, strings, terms = tables
    out = []
    for token in language.tokenize(text):
        if token.type == TOKEN_IDENT:
            out.append(_restore_ident(token, by_word, index, result, line))
        elif token.type == TOKEN_STRING:
            out.append(_restore_string(token, strings, result, language, terms, tables, line))
        elif token.type == TOKEN_COMMENT:
            out.append(_restore_comment(token.text, by_word, strings, result))
        else:
            out.append(token.text)
        line += token.text.count("\n")
    return "".join(out)


def _restore_comment(text: str, by_word: dict, strings: dict, result) -> str:
    """Kept comment: whole words alias -> original."""

    def repl(match):
        word = match.group(0)
        quoted = _quoted_str(word, strings, result)
        if quoted is not None:
            return quoted
        if word in by_word:
            return by_word[word]
        if not STR_INNER_RE.fullmatch(word):
            return word
        literal = strings.get(word)
        if literal is None:
            _add_once(result.unknown_aliases, word)
            return word
        return literal

    return _QUOTED_STR_OR_WORD_RE.sub(repl, text)


def _scan_incomplete(text: str, warnings: list, line_comment: str = "//") -> None:
    """Incomplete code warnings."""
    for number, line in enumerate(text.split("\n"), 1):
        stripped = line.strip()
        if stripped == "...":
            _add_once(warnings, "incomplete code (line %d): ..." % number)
        elif (
            line_comment
            and stripped.startswith(line_comment)
            and stripped[len(line_comment):].strip() in INCOMPLETE_COMMENTS
        ):
            _add_once(
                warnings,
                "incomplete code (line %d): omitted code comment" % number,
            )
        elif "(...)" in stripped:
            _add_once(warnings, "incomplete code (line %d): (...)" % number)


def restore_code(text: str, mapping: Mapping, language=None) -> RestoreResult:
    """Restore the AI code token by token.

    language (Language object) chooses the lexer. Without one (unknown
    language) the block is restored with restore_plain: there is no
    default language.
    """
    result = RestoreResult()
    if not text:
        return result
    if language is None:
        return restore_plain(text, mapping)
    if language.restore_block is not None:
        return language.restore_block(text, mapping)
    symbols, terms, strings = _alias_tables(mapping)
    by_word = dict(symbols)
    by_word.update(terms)
    index = _embedded_index(_by_lower(symbols, terms))
    tables = (by_word, index, strings, terms)
    result.text = _restore_tokens(_normalize(text), language, tables, result)
    _scan_incomplete(result.text, result.warnings, language.line_comment)
    return result


# A whole quoted STR_n, or a word.
_PLAIN_RE = re.compile(r'"STR_\d+"|[A-Za-z_][A-Za-z0-9_]*')
# Prose and comments: a STR_n the AI already put in quotes ("STR_1" or
# 'STR_1'), or a word. The quoted form becomes the whole literal, which
# brings its own quotes (no doubled quotes).
_QUOTED_STR_OR_WORD_RE = re.compile(r'"STR_\d+"|\'STR_\d+\'|[A-Za-z_][A-Za-z0-9_]*')


def _quoted_str(word: str, strings: dict, result):
    """The literal of a quoted "STR_n" / 'STR_n' word (noted as
    restored), or None when the word is not one or the alias is unknown
    (then the word stays and the alias is noted as unknown)."""
    if len(word) < 3 or word[0] not in "\"'" or word[-1] != word[0]:
        return None
    alias = word[1:-1]
    literal = strings.get(alias)
    if literal is None:
        _add_once(result.unknown_aliases, alias)
        return word
    result.note_restored(alias)
    return literal


def restore_plain(text: str, mapping: Mapping) -> RestoreResult:
    """Language-neutral restoration of a code block whose language is
    unknown: no lexer. A quoted "STR_n" becomes the whole original literal;
    every other word goes through the prose rules (alias -> original,
    NEW_ counted, unknown aliases and suspicious compounds noted). Only
    the language-neutral incomplete code markers are checked."""
    result = RestoreResult()
    if not text:
        return result
    symbols, terms, strings = _alias_tables(mapping)
    by_word = dict(symbols)
    by_word.update(terms)
    index = _embedded_index(_by_lower(symbols, terms))
    out_lines = []
    for number, line_text in enumerate(_normalize(text).split("\n"), 1):
        counter = {"line": number}

        def repl(match):
            word = match.group(0)
            if word.startswith('"'):
                alias = word[1:-1]
                literal = strings.get(alias)
                if literal is None:
                    _add_once(result.unknown_aliases, alias)
                    return word
                result.note_restored(alias)
                return literal
            if word in by_word or word in strings:
                result.note_restored(word)
            return _prose_word(word, counter, by_word, index, strings, result)

        out_lines.append(_PLAIN_RE.sub(repl, line_text))
    result.text = "\n".join(out_lines)
    _scan_incomplete(result.text, result.warnings, None)
    return result


def _prose_word(word, counter, by_word, index, strings, result) -> str:
    """Decision for a prose word. A named NEW_ is already an alias of the
    map (bautizo.py) and is restored before being counted."""
    if word in by_word:
        return by_word[word]
    if word.startswith(NEW_PREFIX):
        result.new_names[word] = result.new_names.get(word, 0) + 1
        return word
    if word in strings:
        return strings[word]
    term = _term_word(word, by_word)
    if term is not None:
        for match in TERM_ANY_CASE_RE.finditer(word):
            result.note_restored("TERM_" + match.group(1))
        return term
    if _alias_shape(word) is not None:
        _add_once(result.unknown_aliases, word)
        return word
    hit = index.lookup(word)
    if hit is not None:
        alias, original, start, end = hit
        result.suspicious.append(
            {
                "token": word,
                "suggestion": word[:start] + original + word[end:],
                "where": counter["line"],
            }
        )
    return word


def restore_prose(text: str, mapping: Mapping) -> RestoreResult:
    """Restore prose (notes, text outside blocks): whole words
    that are aliases -> real name; STR_n -> original literal."""
    result = RestoreResult()
    if not text:
        return result
    symbols, terms, strings = _alias_tables(mapping)
    by_word = dict(symbols)
    by_word.update(terms)
    index = _embedded_index(_by_lower(symbols, terms))
    out_lines = []
    for number, line_text in enumerate(_normalize(text).split("\n"), 1):
        counter = {"line": number}

        def repl(match):
            word = match.group(0)
            quoted = _quoted_str(word, strings, result)
            if quoted is not None:
                return quoted
            return _prose_word(word, counter, by_word, index, strings, result)

        out_lines.append(_QUOTED_STR_OR_WORD_RE.sub(repl, line_text))
    result.text = "\n".join(out_lines)
    return result


def restore_filename(alias_filename: str, mapping: Mapping, warnings: list | None = None):
    """Translate an obfuscated file name to the original.

    Returns the original name, the same name if it starts with NEW_ (new
    file) or None if the file is unknown. Duplicate block markers
    (` #n`) and version markers (`__n`) are removed for the lookup and
    noted in warnings if a list is passed.
    """
    name = (alias_filename or "").strip()
    if name.startswith(NEW_PREFIX):
        # NEW_Validator.kt with NEW_Validator named -> Validator.kt.
        stem, dot, ext = name.partition(".")
        real = mapping.assigned_new_names().get(stem)
        return (real + dot + ext) if real else name
    original = _file_original(mapping, name)
    if original is None:
        base = DUP_MARKER_RE.sub("", name)
        had_marker = base != name
        stem, ext = base, ""
        index = base.rfind(".")
        if index > 0:
            stem, ext = base[:index], base[index:]
        had_suffix = DUP_SUFFIX_RE.search(stem) is not None
        original = _file_original(mapping, DUP_SUFFIX_RE.sub("", stem) + ext)
        if original is not None and warnings is not None:
            if had_marker:
                _add_once(warnings, "duplicate block marker removed: %s" % name)
            if had_suffix:
                _add_once(warnings, "version suffix removed: %s" % name)
    if original is None:
        if warnings is not None:
            _add_once(warnings, "unknown file: %s" % (alias_filename or ""))
        return None
    return original
