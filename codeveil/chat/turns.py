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
from ..languages import profiles
from ..core.lexer import TOKEN_IDENT, tokenize
from ..core.report import MSG_NAME, MSG_TERM, NEW_WORD_RE, add_finding, add_network
from ..core.textproc import Options, _shape_kind

WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
WORDS_RUN_RE = re.compile(r"\w+")
BLOCK_ID_RE = re.compile(r"^b(\d+)$")


@dataclass
class Fragment:
    """Code fragment the human sends."""

    filename: str
    code: str
    label: str = ""
    mode: str = "auto"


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


def _split_filename(filename: str):
    """Splits Stem.ext; without an extension the ext is .kt."""
    index = filename.rfind(".")
    if index <= 0:
        return filename, ".kt"
    return filename[:index], filename[index:]


def _file_alias(filename_real: str, mapping, allowlist) -> str:
    """Base alias name of a real file."""
    known = mapping.files.get(filename_real)
    if known:
        return known
    stem, ext = _split_filename(filename_real)
    if allowlist.keeps(stem):
        mapping.ensure_file(filename_real, filename_real)
        return filename_real
    alias = mapping.alias_of(stem)
    if alias is None:
        alias = mapping.ensure_symbol(stem, _shape_kind(stem))
    obfuscated = alias + ext
    mapping.ensure_file(filename_real, obfuscated)
    return obfuscated


def _build_allowlist(chat, options: Options, fragments=()):
    """Allowlist of the chat with its terms (the same one obfuscate uses).

    Activates the languages of the chat blocks and of the new fragments,
    but only those of the chat profile: an Android chat never keeps names
    through the Swift lists or the other way around. It does not activate
    the whole profile: a Kotlin-only send does not add the XML lists
    (attributes and styles), which would leave names such as `title` or
    `destination` unobfuscated in the code. With none, Kotlin remains.
    """
    from ..core.allowlist import Allowlist

    profile = profiles.for_chat(chat)
    names = [r.filename_real for r in chat.blocks if not r.deleted]
    names += [fragment.filename for fragment in fragments or ()]
    names = [name for name in names if profile.accepts(name)]
    return Allowlist.load_default(
        terms=tuple(chat.terms),
        extra_keep=options.extra_keep,
        force_obfuscate=options.force_obfuscate,
        keep_short_names=options.keep_short_names,
        max_short_len=options.max_short_len,
        active_languages=languages.ids_for_files(names),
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
    profile = profiles.for_chat(chat)
    existing_keys = {
        (record.filename_real, record.label) for record in chat.blocks
        if not record.deleted
    }
    for fragment in fragments or []:
        _validate_name(fragment.filename, "file name")
        if languages.by_filename(fragment.filename) is None:
            raise ChatError(
                ErrorCode.UNSUPPORTED_EXTENSION,
                languages.unsupported_message(fragment.filename),
                {"filename": fragment.filename})
        if not profile.accepts(fragment.filename):
            raise ChatError(
                ErrorCode.EXTENSION_NOT_IN_PROFILE,
                profile.not_allowed_message(fragment.filename),
                {"filename": fragment.filename, "profile": profile.id})
        _validate_name(fragment.label or "", "label", allow_empty=True)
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


def _scan_written_text(text: str, work, message_text: str, report, prose_report) -> None:
    """Leak scan over the outgoing text.

    Removes the NEW_ names and looks for sensitive terms, network data
    and real words with aliases that survived in the text. Plain prose
    words already listed in plain_words_matching are not flagged as a
    leak (they are only a warning).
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
    for word in sorted(set(WORD_RE.findall(real_text))):
        if len(word) < 3 or word.startswith("NEW_") or word in plain:
            continue
        if work.mapping.alias_of(word) is None:
            continue
        if word in present:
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
