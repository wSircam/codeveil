"""Shared pieces of a chat turn: fragments, send validation, the chat
allowlist, alias file names, the leak scan over the outgoing text and
the list of pending NEW_ names.

api.py builds and sends the turn; auto_title.py and naming.py reuse the
leak scan and the allowlist.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..errors import ErrorCode
from .chats import (
    archived_error,
    STATUS_ACTIVE,
    ChatError,
    normalize_text,
)
from .. import languages
from ..android.resources import STANDARD_FILES
from ..core.lexer import TOKEN_IDENT, tokenize
from ..core.report import MSG_NAME, MSG_TERM, NEW_WORD_RE, add_finding, add_network
from ..core.textproc import Options, _shape_kind

WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
WORDS_RUN_RE = re.compile(r"\w+")
BLOCK_ID_RE = re.compile(r"^b(\d+)$")


@dataclass
class Fragment:
    """Code fragment the human sends.

    variant: "" (generic), a variant declared by the language of the
    file name or "auto" (detected from the code when it is accepted).
    label: tells blocks with the same file name apart (the UI uses the
    shortest folder suffix, "groups/adapter"); source: local path of the
    attached file. Both are local only: the AI only sees the block alias
    ("Cls1.kt #2").
    """

    filename: str
    code: str
    label: str = ""
    mode: str = "auto"
    variant: str = languages.AUTO_VARIANT
    source: str = ""


def fragment_variant(fragment) -> str:
    """Resolved variant of an accepted fragment ("auto" is detected)."""
    language = languages.by_filename(fragment.filename)
    if language is None:
        return ""
    return languages.resolve_variant(language, fragment.variant, fragment.code or "")


def _add_once(items: list, value) -> None:
    """Adds value if it is not there (order of first appearance)."""
    if value not in items:
        items.append(value)


def _validate_name(value: str, kind: str, allow_empty: bool = False) -> str:
    """Validates a file name or label: not empty, without separators."""
    name = (value or "").strip()
    if not name:
        if allow_empty:
            return ""
        raise ChatError(ErrorCode.NAME_EMPTY, "%s is empty" % kind, {"kind": kind})
    if any(ch in name for ch in ("/", "\\", "\x00")) or ".." in name:
        raise ChatError(
            ErrorCode.NAME_HAS_SEPARATORS,
            "%s has separators or double dots" % kind, {"kind": kind})
    return name


def _validate_label(value: str) -> str:
    """Validates a label: empty, or folder names joined by "/" (no empty,
    "." or ".." part, no backslash or NUL). It never leaves the app."""
    label = (value or "").strip()
    if not label:
        return ""
    parts = label.split("/")
    if any(ch in label for ch in ("\\", "\x00")) or any(
            not part.strip() or part in (".", "..") for part in parts):
        raise ChatError(
            ErrorCode.NAME_HAS_SEPARATORS,
            "label has an empty, relative or invalid folder", {"kind": "label"})
    return label


def _file_alias(filename_real: str, mapping, allowlist) -> str:
    """Base alias name of a real file."""
    known = mapping.files.get(filename_real)
    if known:
        return known
    stem, ext = languages.split_filename(filename_real)
    # Android's standard values files and the manifest (strings.xml,
    # colors.xml...) keep their name, as in the XML block itself.
    if allowlist.keeps(stem) or (ext.lower() == ".xml" and stem in STANDARD_FILES):
        mapping.ensure_file(filename_real, filename_real)
        return filename_real
    alias = mapping.alias_of(stem)
    if alias is None:
        alias = mapping.ensure_symbol(stem, _shape_kind(stem))
    obfuscated = alias + ext
    mapping.ensure_file(filename_real, obfuscated)
    return obfuscated


def chat_units(chat, fragments=()) -> list:
    """Unit keys (languages.unit_key) of the chat: its non-deleted blocks
    plus the given fragments, without repeats, sorted by (language id,
    variant id). Derived, never stored. A block that a fragment replaces
    (same file name and label) counts with the fragment's variant."""
    replaced = {
        (fragment.filename, fragment.label or "") for fragment in fragments or ()
    }
    keys = []
    for record in chat.blocks:
        if record.deleted or (record.filename_real, record.label) in replaced:
            continue
        language = languages.by_filename(record.filename_real)
        if language is not None:
            keys.append(languages.unit_key(language.id, record.variant))
    for fragment in fragments or ():
        language = languages.by_filename(fragment.filename)
        if language is not None:
            keys.append(languages.unit_key(language.id, fragment_variant(fragment)))
    return languages.sorted_units(keys)


def detect_packs(fragments) -> set:
    """Ids of the library packs imported by the fragments of a send."""
    from .. import libraries
    from ..core.statements import import_routes

    routes = []
    for fragment in fragments or ():
        language = languages.by_filename(fragment.filename)
        if language is None:
            continue
        try:
            tokens = language.tokenize(fragment.code or "")
        except Exception:  # noqa: BLE001 - a block that does not lex detects nothing
            continue
        routes.extend(import_routes(tokens, language))
    return libraries.detect(routes)


def _build_allowlist(chat, options: Options, fragments=()):
    """Union allowlist of the chat with its terms.

    Library packs: the ones the chat already uses plus the ones the
    imports of the new fragments turn on; they are stored in the chat
    (chat.library_packs), so the caller passes the working copy. The packs
    turned on or off by hand in the Libraries panel (chat.packs_on,
    chat.packs_off) decide last (packs.active_packs).

    Activates the units of the chat blocks and of the new fragments. It is
    the allowlist of the prose (message, goal and history) and of the
    leak scan of the outgoing text; obfuscate still obfuscates each block
    with the lists of its own unit only, so a Kotlin block never keeps
    names through the XML or Swift lists. With no blocks only the
    language-independent lists count.
    """
    from ..core.allowlist import Allowlist
    from . import packs

    chat.library_packs = sorted(set(chat.library_packs) | detect_packs(fragments))
    return Allowlist.load_default(
        terms=tuple(chat.terms),
        extra_keep=options.extra_keep,
        force_obfuscate=options.force_obfuscate,
        keep_short_names=options.keep_short_names,
        max_short_len=options.max_short_len,
        active_units=chat_units(chat, fragments),
        active_packs=packs.active_packs(chat.library_packs, chat.packs_on, chat.packs_off),
    )


def _next_block_id(chat) -> str:
    """Next block id: b1, b2, ..."""
    top = 0
    for record in chat.blocks:
        match = BLOCK_ID_RE.match(record.block_id or "")
        if match:
            top = max(top, int(match.group(1)))
    return "b%d" % (top + 1)


def _require_writable(chat) -> None:
    """An archived chat is read-only."""
    if chat.status != STATUS_ACTIVE:
        raise archived_error()


def _validate_send(chat, message: str, fragments: list) -> str:
    """Validations common to a send; ChatError if it fails."""
    _require_writable(chat)
    message = message or ""
    if not message.strip() and not fragments:
        raise ChatError(
            ErrorCode.EMPTY_SEND, "empty send: the message and the fragments are missing")
    existing_keys = {
        (record.filename_real, record.label) for record in chat.blocks
        if not record.deleted
    }
    for fragment in fragments or []:
        _validate_name(fragment.filename, "file name")
        language = languages.by_filename(fragment.filename)
        if language is None:
            raise ChatError(
                ErrorCode.UNSUPPORTED_EXTENSION,
                languages.unsupported_message(fragment.filename),
                {"filename": fragment.filename})
        if not languages.is_variant(language, fragment.variant):
            raise ChatError(
                ErrorCode.UNSUPPORTED_VARIANT,
                languages.unsupported_variant_message(fragment.filename, fragment.variant),
                {"filename": fragment.filename, "variant": str(fragment.variant)})
        _validate_label(fragment.label or "")
        mode = fragment.mode or "auto"
        if mode not in ("auto", "update", "new"):
            raise ChatError(ErrorCode.INVALID_FRAGMENT_MODE, "invalid fragment mode")
        key = (fragment.filename, fragment.label or "")
        if mode == "new" and key in existing_keys:
            raise ChatError(
                ErrorCode.LABEL_EXISTS, "the label already exists: use another label")
        if mode == "update" and key not in existing_keys:
            raise ChatError(
                ErrorCode.BLOCK_TO_UPDATE_MISSING, "the block to update does not exist")
    return message


def _scan_written_text(text: str, work, message_text: str, report, prose_report,
                       header: str = "", header_template: str = "") -> None:
    """Leak scan over the outgoing text.

    Removes the NEW_ names and looks for sensitive terms, network data
    and real words with aliases that survived in the text. Plain prose
    words already listed in plain_words_matching are not flagged as a
    leak (they are only a warning).

    header: the system message that `text` starts with, and
    header_template: its wording before the gaps were filled. A real word
    found only in the header, where the template itself has it (an
    English word such as "example" that is also a package name), is the
    app's wording, not a leak.
    """
    cleaned = NEW_WORD_RE.sub(" ", normalize_text(text))
    lowered = cleaned.lower()
    seen = set()
    for term in work.terms:
        term = (term or "").strip().lower()
        if len(term) >= 3 and term not in seen:
            seen.add(term)
    for term in sorted(seen):
        if term in lowered:
            _add_once(report.errors, MSG_TERM)
            add_finding(report, "term", term)
    add_network(cleaned, report)
    # Only lowercase words are excused; a name with an initial capital is
    # always replaced, so if it survives it is a leak.
    plain = set(
        word
        for word in report.plain_words_matching + prose_report.plain_words_matching
        if not word[:1].isupper()
    )
    real_text = work.goal or ""
    real_text += "\n" + message_text
    for turn in work.turns:
        if turn.role == "message":
            real_text += "\n" + turn.text
    # WORD_RE only gives words of [A-Za-z0-9_]: they match the whole-word
    # regex exactly when they are a maximal run of word characters of the
    # text.
    present = set(WORDS_RUN_RE.findall(cleaned))
    wording = set()
    if header and header_template and text.startswith(header):
        body = NEW_WORD_RE.sub(" ", normalize_text(text[len(header):]))
        body_words = set(WORDS_RUN_RE.findall(body))
        template_words = set(WORDS_RUN_RE.findall(normalize_text(header_template)))
        wording = (present - body_words) & template_words
    for word in sorted(set(WORD_RE.findall(real_text))):
        if len(word) < 3 or word.startswith("NEW_") or word in plain:
            continue
        if work.mapping.alias_of(word) is None:
            continue
        if word in present and word not in wording:
            _add_once(report.errors, MSG_NAME)
            add_finding(report, "name", word)


def _commit(chat, work) -> None:
    """Replaces the chat state with that of the committed copy."""
    for key, value in vars(work).items():
        setattr(chat, key, value)


def new_names_pending(chat) -> dict:
    """NEW_ names in the last version of each block.

    Returns NEW_x -> list of real file names where it appears, minus
    those the human already renamed (chat.resolved_new).
    """
    pending = {}
    for record in chat.blocks:
        if record.deleted or not record.versions:
            continue
        for token in tokenize(record.versions[-1].obf_text):
            if token.type == TOKEN_IDENT and token.text.startswith("NEW_"):
                bucket = pending.setdefault(token.text, [])
                _add_once(bucket, record.filename_real)
    return {
        name: files for name, files in pending.items() if name not in chat.resolved_new
    }
