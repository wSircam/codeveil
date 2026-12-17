"""Block obfuscation: obfuscate.

Takes an InputDoc (prompt, blocks, terms) and produces the obfuscated
document. Traversal order (it determines the alias numbers):
1) sensitive terms (TERM_n in the given order), 2) for each block:
first the file name and then its tokens from left to right, 3) the
prompt.

Rules per token: IDENT is replaced by its alias (except allowlist and
NEW_); STRING with letters or digits is replaced by "STR_n"; COMMENT is
removed except those starting with the marker, which are processed as
prose; CHAR, NUMBER, PUNCT and WS stay as they are. package and import
are processed as a statement. Each removed comment leaves a sentinel;
lines that only had sentinels disappear.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field

from .. import languages
from .allowlist import Allowlist
from ..android import code as android_code
from .lexer import TOKEN_COMMENT, TOKEN_IDENT, TOKEN_STRING
from .mapping import TERM_SHAPE_RE, Mapping
from .platform_members import platform_member_names
from .report import scan_leaks
from .statements import (
    imported_kept_names,
    is_statement,
    kind_of,
    kept_route,
    render_pkg_import,
    route_segments,
    statement_end,
)
from .symbols import merge_symbols
from .textproc import Options, Report, _shape_kind, transform_prose

# Reserved file names.
RESERVED_FILENAMES = frozenset(("prompt", "notes", "request"))
# Sentinel that replaces every removed comment.
SENTINEL = "\x00"

IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
ESCAPE_RE = re.compile(r"\\.")


@dataclass
class Block:
    """A code fragment with its file name.

    variant: "" (generic), a variant declared by the block's language or
    "auto" (detected from the code). obfuscate resolves it and the
    obfuscated blocks carry the resolved value.
    """

    filename: str
    code: str
    variant: str = languages.AUTO_VARIANT


@dataclass
class InputDoc:
    """Input document: prompt, blocks and terms."""

    prompt: str
    blocks: list
    terms: list = field(default_factory=list)


@dataclass
class ObfuscationResult:
    """Result of obfuscate. The markdown is filled in later."""

    doc: "InputDoc"
    markdown: str
    mapping: "Mapping"
    report: Report


def _normalize(text: str) -> str:
    """Normalize line breaks to \\n."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _strip_backticks(text: str) -> str:
    """Remove the backticks at both ends of an IDENT."""
    if len(text) >= 2 and text.startswith("`") and text.endswith("`"):
        return text[1:-1]
    return text


def _is_identifier(text: str) -> bool:
    """True if text is a valid simple identifier."""
    return IDENT_RE.match(text) is not None


def _string_keep(body: str) -> bool:
    """True if the string is left as is."""
    if "$" in body:
        return False
    stripped = ESCAPE_RE.sub("", body)
    return not any(c.isalpha() or c.isdigit() for c in stripped)


def _add_once(items: list, value: str) -> None:
    """Add value if it is not there (first appearance order)."""
    if value not in items:
        items.append(value)


def _add_kept(report: Report, allowlist, name: str) -> None:
    """Record a name left unobfuscated in report.kept."""
    category = allowlist.category_of(name)
    if not category or category == "keywords":
        return
    bucket = report.kept.setdefault(category, [])
    _add_once(bucket, name)


# ----------------------------------------------------------------------
# Body of a block (token rules, strings and comments)
# ----------------------------------------------------------------------


def _render_string(text: str, mapping, report, language) -> str:
    """Apply the string rule: keep or replace by STR_n.

    A string with interpolation (Kotlin $x and ${}, Swift \\( )) is
    replaced whole and counted in strings_interpolated.
    """
    body = languages.string_body(text)
    interpolated = language.interpolation.search(body) is not None
    if _string_keep(body) and not interpolated:
        return text
    alias = mapping.ensure_string(text)
    if interpolated:
        report.strings_interpolated += 1
    report.strings_total += 1
    return '"%s"' % alias


def _render_comment(text, marker, mapping, allowlist, options, report, language) -> str:
    """Comment: prose if it starts with the marker; sentinel otherwise."""
    line_prefix = language.line_comment + marker
    opening, closing = language.block_comment
    block_prefix = opening + marker
    if text.startswith(line_prefix):
        body = text[len(line_prefix):]
        return line_prefix + transform_prose(
            body, mapping, allowlist, options, report
        )
    if text.startswith(block_prefix):
        body = text[len(block_prefix):]
        if body.endswith(closing):
            inner = transform_prose(
                body[:-len(closing)], mapping, allowlist, options, report
            )
            return block_prefix + inner + closing
        return block_prefix + transform_prose(body, mapping, allowlist, options, report)
    return SENTINEL


def _clean_sentinels(text: str) -> str:
    """Remove lines with only sentinels and clean the others."""
    if SENTINEL not in text:
        return text
    kept = []
    for line in text.split("\n"):
        if SENTINEL in line:
            if not line.replace(SENTINEL, "").strip():
                continue
            line = line.replace(SENTINEL, "").rstrip()
        kept.append(line)
    return "\n".join(kept)


def _obfuscate_code(tokens, mapping, allowlist, options, report, symbols, language,
                    ctx=None) -> str:
    """Obfuscate the tokens of a block one by one.

    ctx (Android context) adds R.<type>.<name> and the view access
    plugins in the languages with android=True.
    """
    out = []
    index = 0
    total = len(tokens)
    android = android_code.Kotlin(ctx) if ctx is not None and language.android else None
    hook = android.ident_import if android is not None else None
    route_names = route_segments(tokens, language)
    in_route = set()
    while index < total:
        token = tokens[index]
        if is_statement(tokens, index, language):
            end = statement_end(tokens, index)
            out.append(
                render_pkg_import(
                    tokens, index, end, mapping, allowlist, symbols, language, hook
                )
            )
            index = end
            continue
        if token.type == TOKEN_IDENT and android is not None:
            done = android.ident(tokens, index)
            if done is not None:
                out.append(done[0])
                index = done[1]
                continue
        if token.type == TOKEN_IDENT and index not in in_route:
            in_route.update(kept_route(tokens, index, route_names, allowlist, language))
        if token.type == TOKEN_IDENT:
            name = _strip_backticks(token.text)
            if not name:
                out.append(token.text)
            elif index in in_route:
                # android.widget.Toast or org.example.app.MainActivity.class
                # written in full: see kept_route.
                out.append(token.text)
                if name[:1].islower():
                    _add_once(report.route_words, name)
            elif allowlist.keeps(name):
                out.append(token.text)
                _add_kept(report, allowlist, name)
            else:
                out.append(mapping.ensure_symbol(name, kind_of(symbols, name)))
        elif token.type == TOKEN_STRING:
            out.append(_render_string(token.text, mapping, report, language))
        elif token.type == TOKEN_COMMENT:
            out.append(
                _render_comment(
                    token.text, options.comment_marker, mapping, allowlist,
                    options, report, language,
                )
            )
        else:
            out.append(token.text)
        index += 1
    return _clean_sentinels("".join(out))


# ----------------------------------------------------------------------
# File names
# ----------------------------------------------------------------------


def _obfuscate_filename(filename, mapping, allowlist, symbols) -> str:
    """Obfuscated file name: alias.ext or File_n.ext."""
    stem, ext = languages.split_filename(filename)
    # An existing map already stored the name: it is respected as is.
    existing = mapping.files.get(filename)
    if existing is not None:
        return existing
    if _is_identifier(stem):
        if allowlist.keeps(stem):
            return filename
        entry = symbols.get(stem)
        # The class alias is reused only if the file is named after a
        # declared class (Cls1.kt); otherwise the file has its own FileN
        # alias and does not consume a symbol alias (prop8.kt).
        if entry is not None and entry[0] >= 4 and entry[1] == "Cls":
            obfuscated = mapping.ensure_symbol(stem, "Cls") + ext
            return mapping.ensure_file(filename, obfuscated)
    obfuscated = mapping.next_file_alias() + ext
    return mapping.ensure_file(filename, obfuscated)


def _block_filename(block, language, tokens, ctx, mapping, allowlist, symbols) -> str:
    """Obfuscated name of a block: the language one (XML: resource
    alias) or the general one."""
    if language.obfuscate_name is not None:
        return language.obfuscate_name(block.filename, tokens, ctx)
    return _obfuscate_filename(block.filename, mapping, allowlist, symbols)


# ----------------------------------------------------------------------
# obfuscate
# ----------------------------------------------------------------------


def _valid_terms(terms, mapping, report) -> list:
    """Valid terms without duplicates; invalid ones give an error once."""
    unique = []
    for term in terms:
        term = (term or "").strip()
        if term and term not in unique:
            unique.append(term)
    valid = []
    for term in unique:
        if len(term) < 3:
            message = "invalid sensitive term: length %d (minimum 3)" % len(term)
            if message not in report.errors:
                report.errors.append(message)
            continue
        if mapping.is_alias(term):
            message = "invalid sensitive term: has the shape of an alias"
            if message not in report.errors:
                report.errors.append(message)
            continue
        valid.append(term)
    return valid


def _validate_blocks(doc, report):
    """Normalize and validate the blocks; assign a language to each and
    resolve its variant.

    An invalid name, an extension without a language or a variant its
    language does not declare gives an error and the block is not
    obfuscated (never blindly).
    """
    valid_blocks = []
    langs = []
    for block in doc.blocks:
        filename = (block.filename or "").strip()
        if not filename or filename.lower() in RESERVED_FILENAMES:
            report.errors.append("block with an invalid file name")
            continue
        language = languages.by_filename(filename)
        if language is None:
            _add_once(report.errors, languages.unsupported_message(filename))
            continue
        variant = getattr(block, "variant", languages.AUTO_VARIANT)
        if not languages.is_variant(language, variant):
            _add_once(report.errors, languages.unsupported_variant_message(filename, variant))
            continue
        code = _normalize(block.code or "")
        variant = languages.resolve_variant(language, variant, code)
        valid_blocks.append(Block(filename, code, variant))
        langs.append(language)
    return valid_blocks, langs


def _activate(allowlist, valid_blocks, langs):
    """Union allowlist: the units of the submission active (plus the
    explicit ones the caller gave, e.g. the chat units)."""
    keys = list(allowlist.units)
    for block, language in zip(valid_blocks, langs):
        key = languages.unit_key(language.id, block.variant)
        if key not in keys:
            keys.append(key)
    if keys == list(allowlist.units):
        return allowlist
    return allowlist.with_units(keys)


def _block_allowlists(allowlist, valid_blocks, langs) -> list:
    """Per-block allowlists: each block keeps only the lists of its own
    unit (plus the language-independent lists and the extras of the
    union allowlist)."""
    cache = {}
    result = []
    for block, language in zip(valid_blocks, langs):
        key = languages.unit_key(language.id, block.variant)
        if key not in cache:
            cache[key] = allowlist.for_unit(language.id, block.variant)
        result.append(cache[key])
    return result


def _block_context(ctx, allowlist):
    """Copy of the Android context with the block's own allowlist."""
    if ctx is None or ctx.allowlist is allowlist:
        return ctx
    clone = copy.copy(ctx)
    clone.allowlist = allowlist
    return clone


def _scan_blocks(valid_blocks, langs, all_tokens) -> dict:
    """Pre-scan of all the blocks plus the stems."""
    symbols = {}
    for block, language, tokens in zip(valid_blocks, langs, all_tokens):
        found = language.scan_symbols(tokens)
        symbols = merge_symbols(symbols, found)
        stem, _ = languages.split_filename(block.filename)
        if _is_identifier(stem):
            symbols = merge_symbols(symbols, {stem: (1, _shape_kind(stem))})
    return symbols


def _reserve(mapping, allowlist, symbols, valid_blocks, all_tokens, prompt,
             block_allowlists) -> None:
    """Reservation: IDENTs that are kept (each by its own block's
    allowlist), original names and kept words of the prompt (union
    allowlist). The reserved set is the union: an alias must never equal
    a name left plain anywhere."""
    reserved = set(symbols.keys())
    for block, tokens, block_allow in zip(valid_blocks, all_tokens, block_allowlists):
        for token in tokens:
            if token.type != TOKEN_IDENT:
                continue
            name = _strip_backticks(token.text)
            if block_allow.keeps(name):
                reserved.add(name)
        stem, _ = languages.split_filename(block.filename)
        if block_allow.keeps(stem):
            reserved.add(stem)
    known = None
    for word in WORD_RE.findall(prompt):
        if allowlist.keeps(word):
            reserved.add(word)
        elif mapping.is_alias(word) or TERM_SHAPE_RE.fullmatch(word):
            # A word with the shape of an alias that this map never handed
            # out is the human's own (a constant URL_1, a real fn7): no
            # alias may take it, or the AI and restore would mix them up.
            if known is None:
                known = mapping.known_aliases()
            if word not in known:
                reserved.add(word)
    mapping.reserve(sorted(reserved))


def _finish_report(report, mapping, initial_counters, initial_resources) -> None:
    """Final report: sorted kept and counts per alias type (Android
    resources as res_<type>)."""
    for category in sorted(report.kept):
        report.kept[category] = sorted(report.kept[category])
    counts = {}
    for prefix in sorted(mapping.counters):
        delta = mapping.counters[prefix] - initial_counters.get(prefix, 0)
        if delta > 0:
            counts[prefix] = delta
    for res_type in sorted(mapping.resources.counters):
        delta = mapping.resources.counters[res_type] - initial_resources.get(res_type, 0)
        if delta > 0:
            counts["res_" + res_type] = delta
    report.counts = counts


def obfuscate(doc, options, mapping=None, allowlist=None):
    """Obfuscate a whole document. Returns an ObfuscationResult.

    If mapping is None a new one is created; if an existing one is
    passed, the existing aliases are kept and the counters continue. If
    allowlist is None the default one is loaded with the given options.
    Each block uses the lexer and classification of the language of its
    extension and is obfuscated with the allowlist of its own unit
    (language + variant); the prompt, the reservation and the leak scan
    use the union allowlist of all the units (plus the explicit units of
    the given allowlist).
    """
    if mapping is None:
        mapping = Mapping()
    report = Report()
    if options is None:
        options = Options()
    if allowlist is None:
        allowlist = Allowlist.load_default(
            terms=tuple(doc.terms),
            extra_keep=options.extra_keep,
            force_obfuscate=options.force_obfuscate,
            keep_short_names=options.keep_short_names,
            max_short_len=options.max_short_len,
        )
    initial_counters = dict(mapping.counters)
    initial_resources = dict(mapping.resources.counters)

    # 1. Normalize line breaks and validate block names.
    prompt = _normalize(doc.prompt or "")
    valid_blocks, langs = _validate_blocks(doc, report)
    allowlist = _activate(allowlist, valid_blocks, langs)

    # 2 and 3. Pre-scan and name reservation.
    # Each block is tokenized once and the tokens are reused.
    all_tokens = [
        language.tokenize(block.code) for block, language in zip(valid_blocks, langs)
    ]
    allowlist = android_code.extend_allowlist(allowlist, langs, all_tokens)
    # An import kept because of a package prefix leaves its name as is in the body.
    allowlist = allowlist.with_extra(
        "import", imported_kept_names(all_tokens, langs, allowlist)
    )
    symbols = _scan_blocks(valid_blocks, langs, all_tokens)
    # ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE: constants and nested types
    # of a kept platform type stay, in the code and in the message.
    allowlist = allowlist.with_extra(
        "platform", platform_member_names(all_tokens, langs, allowlist, symbols)
    )
    block_allowlists = _block_allowlists(allowlist, valid_blocks, langs)
    _reserve(mapping, allowlist, symbols, valid_blocks, all_tokens, prompt,
             block_allowlists)
    ctx = android_code.create_context(
        mapping, allowlist, symbols, options, report, valid_blocks, langs, all_tokens
    )

    # First in the traversal order: sensitive terms in the given order.
    for term in _valid_terms(doc.terms, mapping, report):
        mapping.ensure_term(term)

    # 4 to 6. For each block: file name and then tokens.
    obfuscated_blocks = []
    seen_filenames = {}
    for block, language, tokens, block_allow in zip(
        valid_blocks, langs, all_tokens, block_allowlists
    ):
        block_ctx = _block_context(ctx, block_allow)
        obfuscated_name = _block_filename(
            block, language, tokens, block_ctx, mapping, block_allow, symbols
        )
        seen = seen_filenames.get(block.filename, 0) + 1
        seen_filenames[block.filename] = seen
        if seen > 1:
            obfuscated_name = "%s #%d" % (obfuscated_name, seen)
        obfuscated_code = (
            language.obfuscate_block(tokens, block_ctx) if language.obfuscate_block
            else _obfuscate_code(
                tokens, mapping, block_allow, options, report, symbols, language,
                block_ctx,
            )
        )
        obfuscated_blocks.append(Block(obfuscated_name, obfuscated_code, block.variant))

    # Last in the traversal order: the prompt.
    obfuscated_prompt = transform_prose(
        prompt, mapping, allowlist, options, report
    )
    for word in WORD_RE.findall(prompt):
        if allowlist.keeps(word):
            _add_kept(report, allowlist, word)

    # declared_but_kept: declarations (class/fun) left by the allowlist.
    for name, entry in sorted(symbols.items()):
        if entry[0] == 4 and allowlist.keeps(name):
            _add_once(report.declared_but_kept, name)

    # android.widget.Toast next to a project package called "widget": the
    # word stays in the platform route, so it is a warning (like a plain
    # word in the message), not a leak that blocks the send.
    for word in report.route_words:
        if mapping.alias_of(word):
            _add_once(report.plain_words_matching, word)

    _finish_report(report, mapping, initial_counters, initial_resources)

    result_doc = InputDoc(
        prompt=obfuscated_prompt, blocks=obfuscated_blocks, terms=list(doc.terms)
    )

    # Leak scan and warnings over the final text.
    original_doc = InputDoc(
        prompt=prompt, blocks=valid_blocks, terms=list(doc.terms)
    )
    scan_leaks(original_doc, result_doc, mapping, allowlist, report, all_tokens,
               block_allowlists)

    return ObfuscationResult(
        doc=result_doc, markdown="", mapping=mapping, report=report
    )
