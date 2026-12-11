"""Word replacement in prose: prompt and kept comments.

transform_prose processes natural language text (the human prompt and
the comments that start with the marker). Unlike code, here a regex with
word boundaries IS used: prose is not code and the lexer does not apply.

Rules:
1. Spans between single backticks mark words "in backticks".
2. Sensitive terms, BEFORE the word pass: case-insensitive replacement
   by TERM_n, longest terms first. A term with length < 3 or with the
   shape of an alias is an error and is not applied. That way a CamelCase
   term (e.g. a company name) becomes TERM_n and not Cls_n; TERM_n
   already have the shape of an alias and the word pass does not
   reprocess them.
3. Every word [A-Za-z_][A-Za-z0-9_]* is decided as follows:
   - If it is already an alias (Cls1, STR_3, TERM_1, ...) it is not
     reprocessed.
   - keeps(w) -> it is left (includes NEW_ and the allowlist). With
     several units (per-block allowlists), a word kept by only some of
     them that already has an alias goes through the next rule instead.
   - If it is in the map: it is replaced by its alias if it starts with
     an uppercase letter, or has the shape of an identifier, or is in
     backticks, or is followed by "("; otherwise (a lowercase word that
     is also a common word), it is left and added to plain_words_matching.
   - If it is not in the map but has the shape of an identifier, or is in
     backticks with length >= 3: it is added to the map (kind by shape),
     replaced and added to new_in_prompt.
   - Any other word: it is left.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
BACKTICK_RE = re.compile(r"`([^`]*)`")
# Identifier shape: lowercase or digit followed by uppercase
# (camelCase or compound PascalCase), or contains an underscore.
CAMEL_RE = re.compile(r"[a-z0-9][A-Z]")
CONST_SHAPE_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")


@dataclass
class Options:
    """Obfuscation options of a document."""

    keep_short_names: bool = True
    max_short_len: int = 2
    comment_marker: str = "@ai"
    extra_keep: frozenset = frozenset()
    force_obfuscate: frozenset = frozenset()


@dataclass
class Report:
    """Review report data; filled in by obfuscate."""

    kept: dict = field(default_factory=dict)
    strings_total: int = 0
    strings_interpolated: int = 0
    new_in_prompt: list = field(default_factory=list)
    plain_words_matching: list = field(default_factory=list)
    declared_but_kept: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    counts: dict = field(default_factory=dict)
    # One opaque fingerprint per leak occurrence identity (report.py,
    # add_finding): finer than `errors`, which only says the category.
    findings: list = field(default_factory=list)
    # The same leaks with their raw value, {kind, value}, so the preview
    # can point at them in the text. Only for the preview on screen: never
    # stored (report_view leaves it out).
    leaks: list = field(default_factory=list)


def _add_once(items: list, value: str) -> None:
    """Add value to the list if it is not there (first appearance order)."""
    if value not in items:
        items.append(value)


def _has_ident_shape(word: str) -> bool:
    """True if the word looks like a compound identifier."""
    if "_" in word:
        return True
    return CAMEL_RE.search(word) is not None


def _shape_kind(word: str) -> str:
    """Kind by shape, without code context (simple decision)."""
    if "_" in word and CONST_SHAPE_RE.match(word):
        return "CONST"
    if word[:1].isupper():
        return "Cls"
    return "prop"


def _split_backtick_segments(text: str) -> list:
    """Split the text into (segment, in_backticks); backticks are kept."""
    segments = []
    position = 0
    for match in BACKTICK_RE.finditer(text):
        if match.start() > position:
            segments.append((text[position:match.start()], False))
        segments.append(("`", None))  # opening backtick, kept
        segments.append((match.group(1), True))
        segments.append(("`", None))  # closing backtick, kept
        position = match.end()
    if position < len(text):
        segments.append((text[position:], False))
    return segments


def _replace_words(text: str, mapping, allowlist, report) -> str:
    """Word pass over the whole text."""
    segments = _split_backtick_segments(text)
    out = []
    for segment, in_backticks in segments:
        if in_backticks is None or not segment:
            out.append(segment)
            continue
        out.append(
            _replace_words_in_segment(
                segment, bool(in_backticks), mapping, allowlist, report
            )
        )
    return "".join(out)


def _replace_words_in_segment(
    segment: str, in_backticks: bool, mapping, allowlist, report
) -> str:
    """Apply the word decision to a prose segment."""
    out = []
    position = 0
    for match in WORD_RE.finditer(segment):
        out.append(segment[position:match.start()])
        word = match.group(0)
        out.append(
            _decide_word(
                segment, match.end(), word, in_backticks, mapping, allowlist, report
            )
        )
        position = match.end()
    out.append(segment[position:])
    return "".join(out)


def _decide_word(
    segment: str, end: int, word: str, in_backticks: bool, mapping, allowlist, report
) -> str:
    """Decision for a prose word."""
    if mapping.is_alias(word):
        return word
    alias = mapping.alias_of(word)
    # A word kept by some units of the send but not by all of them (title
    # is an Android XML attribute but a Kotlin property) stays plain only
    # if it has no alias yet; otherwise the alias heuristic below decides.
    if allowlist.keeps(word) and (alias is None or allowlist.keeps_everywhere(word)):
        return word
    if alias is not None:
        followed = end < len(segment) and segment[end] == "("
        # A code name with an initial capital (Payment, Foo) is always
        # replaced: leaving it would be a leak.
        capitalized = word[:1].isupper()
        if capitalized or _has_ident_shape(word) or in_backticks or followed:
            return alias
        _add_once(report.plain_words_matching, word)
        return word
    if _has_ident_shape(word) or (in_backticks and len(word) >= 3):
        new_alias = mapping.ensure_symbol(word, _shape_kind(word))
        _add_once(report.new_in_prompt, word)
        return new_alias
    return word


def _valid_terms(mapping, allowlist, report) -> list:
    """Valid terms, without duplicates, from longest to shortest.

    A term with length < 3 or with the shape of an alias is reported as
    an error and omitted. The message never quotes the term.
    """
    unique = []
    for term in allowlist.terms:
        if term and term not in unique:
            unique.append(term)
    valid = []
    for term in unique:
        if len(term) < 3:
            report.errors.append(
                "invalid sensitive term: length %d (minimum 3)" % len(term)
            )
            continue
        if mapping.is_alias(term):
            report.errors.append("invalid sensitive term: has the shape of an alias")
            continue
        valid.append(term)
    return sorted(valid, key=lambda item: (-len(item), item))


def _apply_terms(text: str, mapping, allowlist, report) -> str:
    """Sensitive terms pass: case-insensitive, longest first."""
    # TERM_n aliases are assigned in the given order of the terms; the
    # replacement uses the alternation sorted from longest to shortest.
    given = []
    for term in allowlist.terms:
        if term and term not in given:
            given.append(term)
    terms = _valid_terms(mapping, allowlist, report)
    if not terms:
        return text
    aliases = {term: mapping.ensure_term(term) for term in given}
    # Alternation from longest to shortest; word boundary on both sides.
    pattern = re.compile(
        r"\b(" + "|".join(re.escape(term) for term in terms) + r")\b",
        re.IGNORECASE,
    )
    lowered = [term.lower() for term in terms]

    def replace(match):
        matched = match.group(0).lower()
        for index, term in enumerate(lowered):
            if matched == term:
                return aliases[terms[index]]
        return match.group(0)

    return pattern.sub(replace, text)


def transform_prose(text: str, mapping, allowlist, options, report) -> str:
    """Obfuscate prose text (prompt or kept comment).

    Applies the sensitive terms pass first (they have priority) and then
    the word pass, which does not reprocess TERM_n. Backticks are kept.
    Returns the transformed text and fills report.new_in_prompt,
    report.plain_words_matching and report.errors.
    """
    if not text:
        return text
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    without_terms = _apply_terms(normalized, mapping, allowlist, report)
    return _replace_words(without_terms, mapping, allowlist, report)
