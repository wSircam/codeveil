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

from .traces import apply_stack_traces
from .traces.base import FIRST_SEGMENTS as _FIRST_SEGMENTS
from .traces.base import shape_kind as _shape_kind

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
    # Lowercase segments of platform routes written in full in the code
    # (android.widget.Toast): kept as is even when the same word is also a
    # project name (internal; see the end of obfuscate()).
    route_words: list = field(default_factory=list)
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
        # An alias the human quotes back travels as it is. A real name that
        # only looks like one (the code has its own fn1, sent as fn2) gets
        # its alias; when it is also an alias in use the word is ambiguous
        # and stays as is, and the leak scan reports it.
        entry = mapping.symbols.get(word)
        if entry is not None and word not in mapping.known_aliases():
            return entry["alias"]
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
    start = end - len(word)
    if (word in _FIRST_SEGMENTS and segment[end:end + 1] == "."
            and segment[start - 1:start] != "."):
        # The first segment of a dotted route (`com.shop.Cart`) stays, as
        # in code blocks: aliasing it here made it a "leak" in the code.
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


# Characters trimmed from both ends of a URL word (sentence punctuation).
_URL_TRIM_END = ".,;:!?)]}>'\""


# A URL inside a whitespace-delimited word: scheme, "://", then anything up
# to a quote, bracket or backtick.
_URL_IN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s\"'`<>()\[\]{}]+")


def network_values(text: str) -> list:
    """(kind, value) of every network value of prose, in replacement order:
    URLs, then emails, IPv4 addresses and hosts (report.network_matches
    rules: same regexes and the same Android namespace exemption). Each
    later kind is searched in the text left after the earlier ones, so a
    host inside a URL or an email is not found twice."""
    from .report import EMAIL_RE, HOST_RE, IPV4_RE, NS_URL_RE

    found = []
    rest = NS_URL_RE.sub(" ", text) if "schemas.android.com" in text else text
    if "://" in rest:
        for word in rest.split():
            if "://" not in word:
                continue
            # The URL starts at its scheme and stops at a quote or bracket, so
            # code pasted around it (`.baseUrl("https://...")`) stays out.
            for match in _URL_IN_WORD_RE.finditer(word):
                value = match.group(0).rstrip(_URL_TRIM_END)
                if "://" in value and ("url", value) not in found:
                    found.append(("url", value))
        for _kind, value in found:
            rest = rest.replace(value, " ")
    for kind, pattern, needed in (("email", EMAIL_RE, "@"), ("ip", IPV4_RE, "."),
                                  ("host", HOST_RE, ".")):
        if needed not in rest:
            continue
        values = []
        for match in pattern.finditer(rest):
            if (kind, match.group(0)) not in found and match.group(0) not in values:
                values.append(match.group(0))
        for value in values:
            found.append((kind, value))
            rest = rest.replace(value, " ")
    return found


def _apply_network(text: str, mapping) -> str:
    """Network values pass: every URL, email, IP and host becomes its
    marker (URL_1, EMAIL_1, IP_1, HOST_1) kept in the chat map, so the
    send is not blocked and the answer gets the real value back."""
    if not any(char in text for char in ":@."):
        return text
    # Longest first, so a URL that starts with a shorter one stays whole.
    for kind, value in sorted(network_values(text), key=lambda item: -len(item[1])):
        alias = mapping.ensure_network(kind, value)
        if kind == "host":
            text = re.sub(r"(?<![\w.-])%s(?![\w-])" % re.escape(value), alias, text)
        else:
            text = text.replace(value, alias)
    return text


# A package or import statement on its own line of prose (code pasted in
# the message instead of attached): keyword, dotted route, optional `.*`.
_STATEMENT_LINE_RE = re.compile(
    r"^(?P<lead>[ \t>]*)(?P<kind>package|import)(?P<gap>[ \t]+)"
    r"(?P<route>[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+)(?P<star>\.\*)?",
    re.MULTILINE)


def _apply_statements(text: str, mapping, allowlist) -> str:
    """Package and import lines pasted in prose get the rule of code blocks:
    each route segment becomes a pkg alias (a known first segment such as
    `com` stays), unless the allowlist keeps the whole route (framework or
    library prefix). The imported name (last segment of an import) is
    kept by the allowlist or aliased by its shape (Cls, fn, prop, CONST)."""

    def repl(match):
        route = match.group("route")
        if allowlist.keeps_package(route):
            return match.group(0)
        segments = route.split(".")
        keep_last = match.group("kind") == "import" and not match.group("star")
        out = []
        for position, segment in enumerate(segments):
            if position == 0 and segment in _FIRST_SEGMENTS:
                out.append(segment)
            elif keep_last and position == len(segments) - 1:
                # The imported name: kept by the allowlist or aliased by its
                # shape, as in a code block.
                out.append(segment if allowlist.keeps(segment)
                           else mapping.ensure_symbol(segment, _shape_kind(segment)))
            else:
                out.append(mapping.ensure_symbol(segment, "pkg"))
        return (match.group("lead") + match.group("kind") + match.group("gap")
                + ".".join(out) + (match.group("star") or ""))

    if "package" not in text and "import" not in text:
        return text
    return _STATEMENT_LINE_RE.sub(repl, text)


def transform_prose(text: str, mapping, allowlist, options, report) -> str:
    """Obfuscate prose text (prompt or kept comment).

    Package and import lines pasted in the prose get the code rule first
    (route segments become pkg aliases). Then the network values pass (URLs, emails, IPs and hosts
    become URL_n, EMAIL_n, IP_n, HOST_n), then the sensitive terms pass
    and then the word pass, which does not reprocess the markers or TERM_n. Backticks are kept.
    Returns the transformed text and fills report.new_in_prompt,
    report.plain_words_matching and report.errors.
    """
    if not text:
        return text
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    # Statements first: a route such as com.acme.net is not a host name.
    normalized = _apply_statements(normalized, mapping, allowlist)
    # Stack frames and qualified names: their result is final, so it is set
    # aside from the later passes and put back at the end.
    kept = []

    def protect(value: str) -> str:
        kept.append(value)
        return "\ue000" + chr(0xE100 + len(kept) - 1) + "\ue001"

    normalized = apply_stack_traces(normalized, mapping, allowlist, protect)
    normalized = _apply_network(normalized, mapping)
    without_terms = _apply_terms(normalized, mapping, allowlist, report)
    out = _replace_words(without_terms, mapping, allowlist, report)
    for index, value in enumerate(kept):
        out = out.replace("\ue000" + chr(0xE100 + index) + "\ue001", value)
    return out
