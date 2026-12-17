"""Leak scan and round-trip check.

After obfuscating, scan_leaks reviews the final text (prompt + blocks,
without template) looking for leaks: original names that should have been
obfuscated, sensitive terms that survived and network data (URLs, emails,
IPs and hosts with a known TLD). It also adds warnings to the report.
NEW_ identifiers are ignored in all scans.

check_roundtrip restores an obfuscated fragment with restore_code and
compares it token by token with the original (without WS or COMMENT). If
something does not match, the message gives the number of the first
differing token and its type, never the text; the submission cannot be
forced.

The messages never quote the original name or the code: only aliases,
lengths and the kind of leak.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets

from .. import languages
from .lexer import TOKEN_COMMENT, TOKEN_IDENT, TOKEN_WS
from .restore import restore_code
from .statements import (
    is_statement,
    keeps_verbatim,
    kept_route,
    route_parts,
    route_segments,
    statement_end,
)

# NEW_ identifiers: ignored in all scans.
NEW_WORD_RE = re.compile(r"\bNEW_[A-Za-z0-9_]*")
# Simple email: local@domain.with.some.dot.
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
# IPv4: four groups of 1 to 3 digits separated by dots.
IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
# Host with one of the TLDs looked for.
# A host does not continue with ".Name": java.net.URI and android.net.Uri
# are package routes, not hosts.
HOST_RE = re.compile(r"\b(?:[A-Za-z0-9-]+\.)+(?:com|mx|net|org)\b(?!\.[A-Za-z_])")
# Android namespace URLs exempt from the network scan: only these
# three, complete and followed by a delimiter.
NS_URL_RE = re.compile(
    r"http://schemas\.android\.com/(?:apk/res/android|apk/res-auto|tools)"
    r"(?=[\"'\s<>]|$)"
)
# Sequence of 8 or more digits (warning).
DIGITS_RE = re.compile(r"\d{8,}")
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# Duplicate block marker of an obfuscated file name (Cls1.kt #2).
DUP_MARKER_RE = re.compile(r" #\d+$")
# Maximal runs of word characters (to look for whole words).
WORDS_RE = re.compile(r"\w+")

MSG_NAME = "leak: original name in the output"
MSG_TERM = "leak: sensitive term in the output"
MSG_URL = "leak: URL in the output"
MSG_EMAIL = "leak: email in the output"
MSG_IP = "leak: IP address in the output"
MSG_HOST = "leak: host name in the output"
MSG_ROUNDTRIP = (
    "round-trip error: first differing token at position %d (type %s)"
)
# Tokens discarded when comparing.
ROUNDTRIP_IGNORED = frozenset((TOKEN_WS, TOKEN_COMMENT))
WARN_DIGITS = "warning: sequence of 8 or more digits"
WARN_NEW_PROMPT = "warning: new names in the prompt (new_in_prompt)"
WARN_PLAIN = (
    "warning: plain words that match identifiers"
    " (plain_words_matching)"
)
WARN_DECLARED = (
    "warning: declared names kept by the allowlist"
    " (declared_but_kept)"
)
WARN_INTERP = "warning: strings with interpolation replaced whole"


def _add_once(items: list, value: str) -> None:
    """Add value if it is not there (no duplicates)."""
    if value not in items:
        items.append(value)


# Key of the finding fingerprints: random per process, so a fingerprint
# cannot be matched against guessed values outside the running app and
# means nothing once it exits (nothing reversible is ever stored).
_FINDING_KEY = secrets.token_bytes(32)


def finding_id(kind: str, value: str) -> str:
    """Opaque identity of one leak finding: its kind ("name", "term",
    "url", "email", "ip", "host") plus a keyed hash of the leaked value.
    Two scans in the same process give the same id for the same leak, and
    a different id for another value of the same kind. The value itself
    never appears in it."""
    digest = hmac.new(_FINDING_KEY, ("%s\0%s" % (kind, value)).encode("utf-8"),
                      hashlib.sha256).hexdigest()[:24]
    return "%s:%s" % (kind, digest)


def add_finding(report, kind: str, value: str) -> None:
    """Record the fingerprint of a leak in report.findings and its raw
    value in report.leaks (once each)."""
    _add_once(report.findings, finding_id(kind, value))
    leaks = getattr(report, "leaks", None)
    if leaks is not None:
        _add_once(leaks, {"kind": kind, "value": value})


def _strip_backticks(text: str) -> str:
    """Remove the backticks at both ends of an IDENT."""
    if len(text) >= 2 and text.startswith("`") and text.endswith("`"):
        return text[1:-1]
    return text


def _language(language):
    """Language given as an object or id; ValueError if missing or
    unknown (there is no default language)."""
    if isinstance(language, languages.Language):
        return language
    found = languages.by_id(language) if isinstance(language, str) else None
    if found is None:
        raise ValueError("unknown language: %r" % (language,))
    return found


def _is_candidate(name: str, allowlist) -> bool:
    """True if name is an original name to watch."""
    if len(name) < 3:
        return False
    if name.startswith("NEW_"):
        return False
    return not allowlist.keeps(name)


def final_text(doc) -> str:
    """Final text to scan: prompt, file names and code."""
    parts = [doc.prompt or ""]
    for block in doc.blocks:
        parts.append(block.filename or "")
        parts.append(block.code or "")
    text = "\n".join(parts)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _mask_kept_paths(code: str, language, allowlist) -> str:
    """Remove from the final code the route of the package and import
    statements that the allowlist leaves on purpose (package prefix or
    allowed module).

    A segment like `view` of `import android.view.View` is part of the
    framework: it does not count as an appearance of a user name. What
    follows the route (the `as` alias) and all the rest of the code is
    kept and scanned. A language with a mask_kept hook (XML) also blanks
    out what it keeps on purpose outside such statements.
    """
    if language.mask_kept is not None:
        code = language.mask_kept(code, allowlist)
    if "import" not in code and "package" not in code:
        return code
    tokens = language.tokenize(code)
    out = []
    index = 0
    total = len(tokens)
    while index < total:
        if not is_statement(tokens, index, language):
            out.append(tokens[index].text)
            index += 1
            continue
        end = statement_end(tokens, index)
        _, _, route_end, segments, dotted = route_parts(tokens, index, end, language)
        if keeps_verbatim(dotted, segments, tokens, allowlist, language):
            out.append(tokens[index].text + " ")
            index_rest = route_end
        else:
            index_rest = index
        out.extend(token.text for token in tokens[index_rest:end])
        index = end
    return "".join(out)


def _block_language(original_name: str, obfuscated_name: str):
    """Language of a block from its original name or else its obfuscated
    one (without the duplicate marker " #n")."""
    if original_name:
        return languages.for_file(original_name)
    return languages.for_file(DUP_MARKER_RE.sub("", obfuscated_name or ""))


def names_scan_text(doc, allowlist, block_allowlists=None, original=None) -> str:
    """Final text for the name scan: like final_text, without the package
    and import routes that the allowlist keeps on purpose (each block's
    own allowlist when block_allowlists is given). original (the input
    document, blocks in the same order) gives the language of each block
    when the obfuscated name lost its extension."""
    parts = [doc.prompt or ""]
    for position, block in enumerate(doc.blocks):
        name = ""
        if original is not None and position < len(original.blocks):
            name = original.blocks[position].filename
        language = _block_language(name, block.filename)
        block_allow = block_allowlists[position] if block_allowlists else allowlist
        parts.append(block.filename or "")
        parts.append(_mask_kept_paths(block.code or "", language, block_allow))
    text = "\n".join(parts)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def original_names(doc, allowlist, tokens_per_block=None) -> list:
    """Original names (length >= 3) not allowed in the input.

    Walks the original code token by token, skipping package and import
    statements (their segments may be left on purpose), and the stems of
    the file names. No duplicates, in order of appearance.
    tokens_per_block (optional) brings the already computed tokens of each
    block, in the same order, to avoid tokenizing twice.
    """
    names = []
    seen = set()
    decided = {}

    def consider(name: str) -> None:
        verdict = decided.get(name)
        if verdict is None:
            verdict = _is_candidate(name, allowlist)
            decided[name] = verdict
        if verdict and name not in seen:
            seen.add(name)
            names.append(name)

    for position, block in enumerate(doc.blocks):
        tokens = tokens_per_block[position] if tokens_per_block is not None else None
        _block_names(block, tokens, allowlist, consider)
    return names


def _block_names(block, tokens, allowlist, consider) -> None:
    """Pass to consider every original name of one block (IDENTs outside
    package and import statements, or the language's leak_names, and the
    stem of the file name)."""
    language = languages.for_file(block.filename or "")
    if tokens is None:
        tokens = language.tokenize(block.code or "")
    if language.leak_names is not None:
        for name in language.leak_names(tokens, allowlist):
            consider(name)
    else:
        _collect_names(tokens, language, allowlist, consider)
    stem, _ = languages.split_filename(block.filename or "")
    if IDENT_RE.match(stem):
        consider(stem)


def _collect_names(tokens: list, language, allowlist, consider) -> None:
    """Pass to consider every IDENT outside package and import statements."""
    index = 0
    total = len(tokens)
    route_names = route_segments(tokens, language)
    in_route = set()
    while index < total:
        token = tokens[index]
        if is_statement(tokens, index, language):
            index = statement_end(tokens, index)
            continue
        if token.type == TOKEN_IDENT and index not in in_route:
            kept = kept_route(tokens, index, route_names, allowlist, language)
            in_route.update(kept)
            if index not in in_route:
                consider(_strip_backticks(token.text))
        index += 1


def _scan_names(original, mapping, allowlist, report, clean: str, tokens=None) -> None:
    """Errors for original names that appear as a whole word.

    Lowercase words in plain_words_matching are already a warning and do
    not give a duplicate error. A name with an initial capital is never
    excused: textproc always replaces it, so if it is still in the final
    text it is a leak.
    """
    plain = set(
        word for word in report.plain_words_matching if not word[:1].isupper()
    )
    words = set(WORDS_RE.findall(clean))
    for name in sorted(set(original_names(original, allowlist, tokens))):
        if name in plain:
            continue
        if _has_word(name, words, clean):
            alias = mapping.alias_of(name)
            message = MSG_NAME
            if alias:
                message = MSG_NAME + " (alias: %s)" % alias
            _add_once(report.errors, message)
            add_finding(report, "name", name)


def _has_word(name: str, words: set, clean: str) -> bool:
    """True if name appears in clean as a whole word (regex with word
    boundaries).

    A name made only of word characters matches if and only if it is a
    maximal run of them (words); otherwise the regex is used.
    """
    if WORDS_RE.fullmatch(name):
        return name in words
    return re.search(r"\b" + re.escape(name) + r"\b", clean) is not None


def _scan_terms(allowlist, clean: str, report) -> None:
    """Errors for a sensitive term that survives as a substring."""
    unique = []
    for term in allowlist.terms:
        term = (term or "").strip()
        if not term or term.lower() in [item.lower() for item in unique]:
            continue
        unique.append(term)
    lowered = clean.lower()
    for term in unique:
        if len(term) >= 3 and term.lower() in lowered:
            _add_once(report.errors, MSG_TERM)
            add_finding(report, "term", term.lower())


_HOST_TLDS = (".com", ".mx", ".net", ".org")


def network_matches(clean: str) -> list:
    """Network leaks of clean as (message, kind, value): every URL, email,
    IPv4 and host, grouped in that order. Each regex only runs if the text
    contains the characters it needs; without them it cannot match and its
    quadratic cost on long runs of letters (blobs, base64) is avoided. A
    URL is the whitespace-delimited word that holds "://" (a plain split,
    linear on any input)."""
    found = []
    if "schemas.android.com" in clean:
        clean = NS_URL_RE.sub(" ", clean)
    if "://" in clean:
        for word in clean.split():
            if "://" in word:
                found.append((MSG_URL, "url", word))
    if "@" in clean and "." in clean:
        found.extend((MSG_EMAIL, "email", m.group(0)) for m in EMAIL_RE.finditer(clean))
    if "." in clean:
        found.extend((MSG_IP, "ip", m.group(0)) for m in IPV4_RE.finditer(clean))
    if any(tld in clean for tld in _HOST_TLDS):
        found.extend((MSG_HOST, "host", m.group(0).lower()) for m in HOST_RE.finditer(clean))
    return found


def network_findings(clean: str) -> list:
    """Network leak messages for clean: URL, email, IPv4 and host, in that
    order, each once."""
    found = []
    for message, _, _ in network_matches(clean):
        _add_once(found, message)
    return found


def add_network(clean: str, report) -> None:
    """Errors (one per kind) and findings (one per value) for the network
    leaks of clean."""
    for message, kind, value in network_matches(clean):
        _add_once(report.errors, message)
        add_finding(report, kind, value)


def _scan_network(clean: str, report) -> None:
    """Errors for URL, email, IPv4 or host with a TLD looked for."""
    add_network(clean, report)


def _collect_warnings(clean: str, report) -> None:
    """Report warnings."""
    if DIGITS_RE.search(clean):
        _add_once(report.warnings, WARN_DIGITS)
    if report.new_in_prompt:
        _add_once(report.warnings, WARN_NEW_PROMPT)
    if report.plain_words_matching:
        _add_once(report.warnings, WARN_PLAIN)
    if report.declared_but_kept:
        _add_once(report.warnings, WARN_DECLARED)
    if report.strings_interpolated:
        _add_once(report.warnings, WARN_INTERP)


def _scan_block_names(original, obfuscated, mapping, allowlist, block_allowlists,
                      report, tokens=None) -> None:
    """Per-block pass for names kept by the union allowlist but not by
    every block: such a name must not survive as a word in a block whose
    own allowlist does not keep it (title plain in an Android XML
    attribute but aliased in Kotlin). Lowercase words already in
    plain_words_matching are excused as in the global scan."""
    pool = []
    seen = set()

    def collect(name: str) -> None:
        if name in seen:
            return
        seen.add(name)
        if len(name) >= 3 and not name.startswith("NEW_") and allowlist.keeps(name):
            pool.append(name)

    for position, block in enumerate(original.blocks):
        block_tokens = tokens[position] if tokens is not None else None
        _block_names(block, block_tokens, allowlist, collect)
    if not pool:
        return
    plain = set(
        word for word in report.plain_words_matching if not word[:1].isupper()
    )
    for position, block in enumerate(obfuscated.blocks):
        block_allow = block_allowlists[position]
        names = [name for name in pool if name not in plain and not block_allow.keeps(name)]
        if not names:
            continue
        language = _block_language(original.blocks[position].filename, block.filename)
        clean = "\n".join((
            block.filename or "",
            _mask_kept_paths(block.code or "", language, block_allow),
        ))
        clean = NEW_WORD_RE.sub(" ", clean.replace("\r\n", "\n").replace("\r", "\n"))
        words = set(WORDS_RE.findall(clean))
        for name in sorted(names):
            if _has_word(name, words, clean):
                alias = mapping.alias_of(name)
                message = MSG_NAME
                if alias:
                    message = MSG_NAME + " (alias: %s)" % alias
                _add_once(report.errors, message)
                add_finding(report, "name", name)


def scan_leaks(original, obfuscated, mapping, allowlist, report, tokens=None,
               block_allowlists=None) -> None:
    """Scan leaks and warnings over the final text.

    original is the input document and obfuscated the result; the scan
    runs over the final text (prompt + blocks, without template). Adds
    errors and warnings to the report. NEW_ identifiers are ignored in all
    scans. tokens (optional) are the tokens of the original code per
    block, already computed. allowlist is the union allowlist of the
    send; block_allowlists (optional, one per block in the same order)
    are the per-block allowlists: with them, a name kept by some block but
    not by another is also checked in each block that does not keep it.
    """
    if block_allowlists is not None and len(block_allowlists) != len(obfuscated.blocks):
        block_allowlists = None
    text = NEW_WORD_RE.sub(" ", final_text(obfuscated))
    names_text = NEW_WORD_RE.sub(" ", names_scan_text(
        obfuscated, allowlist, block_allowlists, original))
    _scan_names(original, mapping, allowlist, report, names_text, tokens)
    if block_allowlists and len(allowlist.units) > 1:
        _scan_block_names(original, obfuscated, mapping, allowlist, block_allowlists,
                          report, tokens)
    _scan_terms(allowlist, text, report)
    _scan_network(text, report)
    _collect_warnings(text, report)


def _ident_text(text: str) -> str:
    """An identifier without redundant backticks: `name` and name are the
    same name when name is simple (restore writes backticks only around a
    name that needs them, so `fooBar` comes back as fooBar)."""
    if len(text) > 2 and text[0] == text[-1] == "`" and IDENT_RE.match(text[1:-1]):
        return text[1:-1]
    return text


def _significant_tokens(text: str, language) -> list:
    """Stream of (type, text) without WS or COMMENT, normalized."""
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    return [
        (token.type, _ident_text(token.text) if token.type == TOKEN_IDENT else token.text)
        for token in language.tokenize(normalized)
        if token.type not in ROUNDTRIP_IGNORED
    ]


def check_roundtrip(original: str, obfuscated: str, mapping, language=None) -> str | None:
    """Round-trip check of a fragment.

    Restores obfuscated with the real restore_code and compares both token
    streams without WS or COMMENT: same count and same text per position.
    Returns None if they match; otherwise the (1-based) number of the
    first differing token and the token type, never the text. language
    (object or id) chooses the lexer; it is required (ValueError without
    it: there is no default language).
    """
    language = _language(language)
    restored = restore_code(obfuscated or "", mapping, language).text
    left = _significant_tokens(original, language)
    # A named NEW_ (bautizo.py) that the human still writes that way
    # travels as is and comes back with its real name: same name.
    named = mapping.assigned_new_names()
    if named:
        left = [
            (kind, named.get(text, text)) if kind == TOKEN_IDENT else (kind, text)
            for kind, text in left
        ]
    right = _significant_tokens(restored, language)
    total = max(len(left), len(right))
    for index in range(total):
        if index >= len(left) or index >= len(right):
            if index < len(left):
                kind = left[index][0]
            else:
                kind = right[index][0]
            return MSG_ROUNDTRIP % (index + 1, kind)
        if left[index] != right[index]:
            return MSG_ROUNDTRIP % (index + 1, left[index][0])
    return None
