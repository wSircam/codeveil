"""Edit a message (rewind) and fork a chat from a message.

Turns have no ids: a message is addressed by its turn number ``n``. Blocks
keep versions that point at the turn that created them.

- rewind(chat, n): drops message n and every turn after it, the block
  versions those turns created and the blocks left with no version. The
  tokens of the dropped calls are added to chat.discarded_tokens, so the
  chat still knows what it spent. The map is never rolled back (it only
  grows, which is harmless). Used on a copy by the edit send: nothing is
  saved unless the send goes well.
- fork_copy(source, n, fresh): a new in-memory chat with the history of
  ``source`` before message n (same map, goal, terms, blocks and reasoning
  level) and the id and provisional title of ``fresh``.
- message_source(chat, n): what the composer needs to edit message n: its
  real text and the real code of the snippets sent with it.
"""

from __future__ import annotations

import copy

from .. import languages
from ..core.restore import restore_code
from ..errors import ErrorCode
from .chats import ChatError


def _message(chat, n: int):
    for turn in chat.turns:
        if turn.n == n and turn.role == "message":
            return turn
    raise ChatError(ErrorCode.INVALID_TURN, "no message with that turn number")


def _tokens_of(turn) -> tuple:
    """(input, output) of a call stored in a turn: the response tokens and
    the automatic title of a message. (0, 0) when there is no valid data."""
    total_in = total_out = 0
    keys = ("tokens",) if turn.role == "response" else ("tokens_title",)
    for key in keys:
        tokens = (turn.meta or {}).get(key)
        if not isinstance(tokens, dict):
            continue
        values = [tokens.get("input"), tokens.get("output")]
        if all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in values):
            total_in += values[0]
            total_out += values[1]
    return total_in, total_out


def _truncate(chat, n: int) -> list:
    """Drops turns >= n and the block versions they created; returns the
    dropped turns."""
    dropped = [turn for turn in chat.turns if turn.n >= n]
    chat.turns = [turn for turn in chat.turns if turn.n < n]
    kept = []
    for record in chat.blocks:
        record.versions = [version for version in record.versions if version.turn < n]
        if record.versions:
            kept.append(record)
    chat.blocks = kept
    return dropped


def rewind(chat, n: int) -> None:
    """Edit: drop message n and everything after it (see the module
    docstring). ChatError(INVALID_TURN) if turn n is not a message."""
    _message(chat, n)
    dropped = _truncate(chat, n)
    spent_in, spent_out = (chat.discarded_tokens or {}).get("input", 0), \
        (chat.discarded_tokens or {}).get("output", 0)
    for turn in dropped:
        tokens_in, tokens_out = _tokens_of(turn)
        spent_in += tokens_in
        spent_out += tokens_out
    if spent_in or spent_out:
        chat.discarded_tokens = {"input": spent_in, "output": spent_out}


def fork_copy(source, n: int, fresh):
    """Fork: ``fresh`` (a new draft chat) takes the history of ``source``
    before message n. ChatError(INVALID_TURN) if turn n is not a message."""
    _message(source, n)
    work = copy.deepcopy(source)
    _truncate(work, n)
    fresh.goal = work.goal
    fresh.terms = list(work.terms)
    fresh.mapping = work.mapping
    fresh.blocks = work.blocks
    fresh.turns = work.turns
    fresh.resolved_new = list(work.resolved_new)
    fresh.library_packs = list(work.library_packs)
    # The draft's own library choices (made before its first send) win
    # over the ones of the source chat.
    chosen_on, chosen_off = set(fresh.packs_on), set(fresh.packs_off)
    fresh.packs_on = sorted((set(work.packs_on) | chosen_on) - chosen_off)
    fresh.packs_off = sorted((set(work.packs_off) | chosen_off) - chosen_on)
    if fresh.reasoning_effort is None:
        fresh.reasoning_effort = work.reasoning_effort
    return fresh


def message_source(chat, n: int) -> dict:
    """{"text", "fragments": [{filename, label, code, variant, source}]}:
    message n as the user wrote it and the snippets sent with it, with
    their real code (restored from the version that turn sent)."""
    turn = _message(chat, n)
    pr_review = (turn.meta or {}).get("pr_review")
    text = str(pr_review.get("note") or "") if isinstance(pr_review, dict) else turn.text
    fragments = []
    for record in chat.blocks:
        version = next((v for v in record.versions if v.turn == n), None)
        if version is None:
            continue
        language = languages.for_file(record.filename_real)
        fragments.append({
            "filename": record.filename_real,
            "label": record.label,
            "code": restore_code(version.obf_text or "", chat.mapping, language).text,
            "variant": record.variant,
            "source": record.source,
        })
    return {"text": text or "", "fragments": fragments}
