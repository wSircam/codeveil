"""Direct API mode in chats (simplified version).

The tool builds the obfuscated conversation and sends it itself to the
configured model (provider.py).

Conversation: a fixed system message (the prompt.systemApi i18n message) and the
previous turns of the chat as user/assistant messages. The human
messages are re-obfuscated with the current map (transform_prose) on
every send; code travels already obfuscated. The new turn carries the
obfuscated prompt and each snippet as a ``` block with its alias file
name.

Safety net: round trip per fragment (it cannot be forced) and leak scan over all the human text that goes out (without
force it is not sent). The response is stored obfuscated; it is
restored when served (response.py).
"""

from __future__ import annotations

import copy
import dataclasses
import re
import time
from dataclasses import dataclass, field

from .turns import (
    _build_allowlist,
    _commit,
    _file_alias,
    _next_block_id,
    _scan_written_text,
    _validate_send,
    chat_units,
)
from .. import languages
from ..contract import LiveEvent
from ..errors import LEAKS_ERROR, ErrorCode
from .chats import (
    BlockRecord,
    ChatError,
    Turn,
    normalize_text,
    now_iso,
)
from ..core.obfuscate import Block, InputDoc, obfuscate
from .live import LiveStream
from ..providers.client import ProviderError, call_full, read_api_key, resolve
from ..providers.stream import call_live
from ..core.report import check_roundtrip
from ..core.restore import DUP_MARKER_RE
from .response import BlockContext, restore_response
from .template import custom_system_text, default_system_text, load_api_system
from .views import _turn_tokens, report_view
from ..core.textproc import Options, Report, transform_prose

NO_MESSAGE = "(no new message; review the files)"
BACKTICKS_RE = re.compile(r"`{3,}")


@dataclass
class ApiResult:
    """Result of previewing or sending in API mode."""

    ok: bool
    report: Report
    system: str = ""
    messages: list = field(default_factory=list)
    text: str = ""
    error: dict = None
    blocking: bool = False
    provider: str = ""
    model: str = ""
    response: dict = None
    tokens: dict = None
    # The new message in parts (message_layout), for the preview.
    layout: list = field(default_factory=list)


def _lang(alias: str) -> str:
    """Tag of the fenced block according to the extension ("" if it has
    none). The " #n" marker of a block with a repeated file name is not
    part of the extension."""
    alias = DUP_MARKER_RE.sub("", alias or "")
    if not languages.extension(alias):
        return ""
    language = languages.by_filename(alias)
    return language.id if language is not None else ""


def _fence(alias: str, code: str) -> str:
    """Fenced block with its alias file name on the previous line."""
    length = max([3] + [len(m) + 1 for m in BACKTICKS_RE.findall(code or "")])
    fence = "`" * length
    return "File: %s\n%s%s\n%s\n%s" % (alias, fence, _lang(alias), code, fence)


def _user_content(goal, message, sent, unchanged, empty) -> str:
    """Text of a human turn as it travels (already obfuscated)."""
    parts = []
    if goal is not None and goal.strip():
        parts.append("Goal: " + goal.strip())
    parts.append((message or "").strip() or empty)
    for alias, code in sent:
        parts.append(_fence(alias, code))
    if unchanged:
        parts.append("Unchanged since the previous submission: " + ", ".join(unchanged))
    return "\n\n".join(parts)


# Kinds of the parts of a message (message_layout).
PART_GOAL = "goal"
PART_TEXT = "text"
PART_PR = "pr"
PART_FILE = "file"
PART_UNCHANGED = "unchanged"


def message_layout(goal, message, sent, unchanged, empty, blocks=(), pr=False) -> list:
    """The parts of a human turn as _user_content joins them, for the
    preview: [{kind, text}] in order, a file part also with alias, real
    name and label (from the chat blocks; local only, never sent).

    pr: the message is a pull request review; its last paragraph is the
    review request built by the app (the user's own words come before it),
    so it is its own part. Joining the texts with blank lines gives
    exactly the content that travels."""
    parts = []
    if goal is not None and goal.strip():
        parts.append({"kind": PART_GOAL, "text": "Goal: " + goal.strip()})
    text = (message or "").strip() or empty
    if pr:
        note, _, request = text.rpartition("\n\n")
        if note.strip():
            parts.append({"kind": PART_TEXT, "text": note})
        parts.append({"kind": PART_PR, "text": request})
    else:
        parts.append({"kind": PART_TEXT, "text": text})
    by_alias = {record.file_alias: record for record in blocks}
    for alias, code in sent:
        record = by_alias.get(alias)
        parts.append({"kind": PART_FILE, "text": _fence(alias, code), "alias": alias,
                      "code": code,
                      "real": record.filename_real if record is not None else "",
                      "label": record.label if record is not None else ""})
    if unchanged:
        parts.append({"kind": PART_UNCHANGED,
                      "text": "Unchanged since the previous submission: " + ", ".join(unchanged)})
    return parts


def _append(messages: list, role: str, content: str) -> None:
    """Adds a message; two in a row with the same role are joined."""
    if messages and messages[-1]["role"] == role:
        messages[-1]["content"] += "\n\n" + content
    else:
        messages.append({"role": role, "content": content})


def _api_alias(base: str, number: int) -> str:
    """Second block of the same file: Cls1.kt #2."""
    return base if number <= 1 else "%s #%d" % (base, number)


def _has_same_names(work) -> bool:
    """True if a non-deleted block (the new blocks of the send included,
    once _apply_fragments ran) has a " #n" marker in its alias."""
    return any(
        not record.deleted and DUP_MARKER_RE.search(record.file_alias or "")
        for record in work.blocks
    )


def _apply_fragments(work, fragments, obf_blocks, allowlist, turn_n) -> dict:
    """Creates or updates blocks in the chat copy; classifies each one."""
    new, updated, unchanged, sent = [], [], [], []
    for fragment, obf in zip(fragments, obf_blocks):
        label = (fragment.label or "").strip()
        record = next(
            (r for r in work.blocks if r.filename_real == fragment.filename
             and r.label == label and not r.deleted),
            None,
        )
        if record is None:
            base = _file_alias(fragment.filename, work.mapping, allowlist)
            same_file = [
                r for r in work.blocks
                if r.filename_real == fragment.filename and not r.deleted
            ]
            # Blocks with the same file name share the base alias and get
            # " #n": the AI tells them apart without any folder name. The
            # number skips the aliases still in use (after a deletion).
            taken = {r.file_alias for r in same_file}
            number = len(same_file) + 1
            while _api_alias(base, number) in taken:
                number += 1
            record = BlockRecord(
                block_id=_next_block_id(work),
                filename_real=fragment.filename,
                label=label,
                file_alias=_api_alias(base, number),
                variant=obf.variant,
                source=fragment.source or "",
            )
            work.blocks.append(record)
            new.append(record.file_alias)
        else:
            # The fragment's variant replaces the stored one (the user may
            # have corrected it); a known local source is kept up to date.
            record.variant = obf.variant
            if fragment.source:
                record.source = fragment.source
            last = record.last_version()
            if last is not None and normalize_text(obf.code) == normalize_text(last.obf_text):
                unchanged.append(record.file_alias)
                continue
            updated.append(record.file_alias)
        record.add_version("human", obf.code, turn_n)
        sent.append([record.file_alias, obf.code])
    return {
        "new": new,
        "updated": updated,
        "unchanged": unchanged,
        "sent": sent,
    }


def _history(work, goal_obf, reobfuscate) -> list:
    """Previous turns as user/assistant messages."""
    messages = []
    for turn in work.turns:
        if turn.role == "message":
            first = not any(m["role"] == "user" for m in messages)
            content = _user_content(
                goal_obf if first else None,
                reobfuscate(turn.text),
                [tuple(item) for item in turn.meta.get("sent") or []],
                list(turn.meta.get("unchanged") or []),
                NO_MESSAGE,
            )
            _append(messages, "user", content)
        elif turn.role == "response":
            _append(messages, "assistant", turn.text or "")
        else:
            # Never send a turn of an unknown role as is: its text may be
            # the human's real, unobfuscated words.
            raise ChatError(ErrorCode.CHAT_CORRUPT_JSON,
                            "corrupt chat: unknown turn role %r" % turn.role)
    return messages


def _compose(work, message, fragments, options, allowlist,
             language=None, home=None, pr=False) -> dict:
    """Obfuscates, checks and builds the whole conversation on the copy.

    ChatError if the round trip fails (it cannot be forced). Mutates
    work: map and block versions of the new turn.
    """
    doc = InputDoc(
        prompt=message,
        blocks=[Block(f.filename, f.code, f.variant) for f in fragments],
        terms=list(work.terms),
    )
    result = obfuscate(doc, options, mapping=work.mapping, allowlist=allowlist)
    for fragment, obf in zip(fragments, result.doc.blocks):
        failure = check_roundtrip(
            fragment.code, obf.code, work.mapping,
            languages.for_file(fragment.filename),
        )
        if failure is not None:
            raise ChatError(ErrorCode.ROUNDTRIP_FAILED, failure)
    turn_n = len(work.turns) + 1
    plan = _apply_fragments(work, fragments, result.doc.blocks, allowlist, turn_n)
    prose_report = Report()

    def reobfuscate(text):
        return transform_prose(text or "", work.mapping, allowlist, options, prose_report)

    goal_obf = reobfuscate(work.goal)
    messages = _history(work, goal_obf, reobfuscate)
    first = not any(m["role"] == "user" for m in messages)
    _append(messages, "user", _user_content(
        goal_obf if first else None,
        result.doc.prompt,
        plan["sent"],
        plan["unchanged"],
        NO_MESSAGE,
    ))
    system = load_api_system(chat_units(work, fragments), language, home, work.mapping,
                             _has_same_names(work))
    output = "\n\n".join([system] + [m["content"] for m in messages if m["role"] == "user"])
    report = result.report
    # The header's own wording (default or the user's override, before its
    # gaps are filled with aliases) is not the user's text: a word of the
    # message that only shows up there (e.g. "example" in "for example") is
    # not a leak.
    template = custom_system_text(home, language)
    if template is None:
        template = default_system_text(language)
    _scan_written_text(output, work, message, report, prose_report,
                       header=system, header_template=template)
    layout = message_layout(goal_obf if first else None, result.doc.prompt, plan["sent"],
                            plan["unchanged"], NO_MESSAGE, work.blocks, pr)
    return {"report": report, "system": system, "messages": messages, "plan": plan,
            "prompt_obf": result.doc.prompt, "layout": layout}


def last_sent_message(chat, options: Options = None, language=None, home=None):
    """The last message of the chat as it travelled to the model (obfuscated:
    its text through the current map plus its snippets as sent), or None
    when the chat has sent nothing. Read only.

    "prompt" is the whole request of that send, rebuilt: the header (system
    message) and every earlier message and answer, as the preview shows
    them. It is rebuilt with the current map and header, so a header line
    that depends on the map may differ from the one that travelled then.
    "system" and "messages" are that request in parts (the header and the
    {role, content} messages), for the Review tab's boxed view.
    """
    options = options or Options()
    messages = [turn for turn in chat.turns if turn.role == "message"]
    if not messages:
        return None
    turn = messages[-1]
    work = copy.deepcopy(chat)
    work.turns = [t for t in work.turns if t.n <= turn.n]
    allowlist = _build_allowlist(work, options)
    report = Report()

    def reobfuscate(text):
        return transform_prose(text or "", work.mapping, allowlist, options, report)

    goal = reobfuscate(work.goal)
    conversation = _history(work, goal, reobfuscate)
    system = load_api_system(chat_units(work), language, home, work.mapping,
                             _has_same_names(work))
    meta = turn.meta or {}
    layout = message_layout(
        goal if len(messages) == 1 else None, reobfuscate(turn.text),
        [tuple(item) for item in meta.get("sent") or []], list(meta.get("unchanged") or []),
        NO_MESSAGE, work.blocks, isinstance(meta.get("pr_review"), dict))
    return {"turn": turn.n, "text": conversation[-1]["content"],
            "prompt": render_conversation(system, conversation),
            "system": system, "messages": conversation, "layout": layout}


PROMPT_PARTS = ("header", "history", "files", "snippets", "message")


def prompt_parts(chat, options: Options = None, language=None, home=None):
    """Rough split of the last request, for the tokens popover: characters
    of the header (system message and goal), the earlier messages and
    answers, the files and the snippets of the last message, and its text.
    "tokens" is the {"input", "output"} the answer to that message reported
    (None when it reported none or did not arrive). None before any send.
    Read only; the header is rebuilt, as in last_sent_message."""
    from ..ui_logic.attachments import attachment_group

    options = options or Options()
    messages = [turn for turn in chat.turns if turn.role == "message"]
    if not messages:
        return None
    last = messages[-1]
    work = copy.deepcopy(chat)
    work.turns = [t for t in work.turns if t.n <= last.n]
    allowlist = _build_allowlist(work, options)
    report = Report()

    def reobfuscate(text):
        return transform_prose(text or "", work.mapping, allowlist, options, report)

    system = load_api_system(chat_units(work), language, home, work.mapping,
                             _has_same_names(work))
    goal = reobfuscate(work.goal)
    history = _history(_without_last(work, last), goal, reobfuscate)
    groups = {}
    for record in work.blocks:
        groups[DUP_MARKER_RE.sub("", record.file_alias or "")] = attachment_group(
            record.label, record.source)
    parts = dict.fromkeys(PROMPT_PARTS, 0)
    parts["header"] = len(system) + (len(goal) if goal and len(messages) == 1 else 0)
    parts["history"] = sum(len(m["content"]) for m in history)
    for alias, code in [tuple(item) for item in last.meta.get("sent") or []]:
        group = groups.get(DUP_MARKER_RE.sub("", alias or ""), "snippet")
        parts["snippets" if group == "snippet" else "files"] += len(_fence(alias, code))
    unchanged = list(last.meta.get("unchanged") or [])
    parts["message"] = len(reobfuscate(last.text).strip() or NO_MESSAGE) + (
        len(", ".join(unchanged)) + 40 if unchanged else 0)
    answer = next((t for t in chat.turns if t.role == "response" and t.n > last.n), None)
    return {"turn": last.n, "parts": parts,
            "tokens": _turn_tokens(answer) if answer is not None else None}


def _without_last(work, last):
    """Copy of the chat without its last message (the earlier history)."""
    earlier = copy.copy(work)
    earlier.turns = [t for t in work.turns if t.n < last.n]
    return earlier


def render_conversation(system: str, messages: list) -> str:
    """Readable text of what is sent (preview)."""
    parts = ["=== system ===\n" + system]
    for message in messages:
        parts.append("=== %s ===\n%s" % (message["role"], message["content"]))
    return "\n\n".join(parts)


MAX_REASONING = 200 * 1024
REASONING_NOTICE = "\n[... reasoning truncated ...]"


def _cap_reasoning(reasoning: str) -> str:
    """Size cap of the stored reasoning (200 KB), with a notice."""
    if len(reasoning.encode("utf-8")) <= MAX_REASONING:
        return reasoning
    cut = reasoning.encode("utf-8")[:MAX_REASONING].decode("utf-8", "ignore")
    return cut + REASONING_NOTICE


def preview_turn_api(chat, message, fragments, options=None,
                     language=None, home=None, pr_review=None) -> ApiResult:
    """Preview: exactly what would be sent, without effects. pr_review
    (as in send_turn_api) only splits the review request into its own
    part of the layout."""
    options = options or Options()
    message = _validate_send(chat, message, fragments)
    work = copy.deepcopy(chat)
    allowlist = _build_allowlist(work, options, fragments)
    try:
        composed = _compose(work, message, fragments, options, allowlist, language, home,
                            pr=isinstance(pr_review, dict))
    except ChatError as error:
        return ApiResult(ok=False, report=Report(), error=error.payload(), blocking=True)
    report = composed["report"]
    return ApiResult(
        ok=not report.errors,
        report=report,
        system=composed["system"],
        messages=composed["messages"],
        text=render_conversation(composed["system"], composed["messages"]),
        error=LEAKS_ERROR if report.errors else None,
        layout=composed["layout"],
    )


MAX_REVIEW_ITEMS = 200


def _saved_review(report) -> dict:
    """Review report to store in the turn meta (the right panel shows it
    per chat). Same dict the UI already receives, with the lists capped;
    only names that are already in the chat map and generic messages,
    nothing from the user text."""
    view = report_view(report)
    for key in ("new_in_prompt", "plain_words_matching", "declared_but_kept",
                "errors", "warnings"):
        view[key] = view[key][:MAX_REVIEW_ITEMS]
    view["kept"] = {cat: items[:MAX_REVIEW_ITEMS]
                    for cat, items in view["kept"].items()}
    return view


def _elapsed_ms(started: float, clock) -> int:
    return max(0, int(round((clock() - started) * 1000)))


def _call(target, key, composed, mapping, on_progress, clock=time.monotonic):
    """Final call to the model: (text, usage, reasoning, timing).

    Streamed when there is someone to notify and the provider does not
    turn streaming off (target.stream); otherwise the usual full call.
    While it streams, on_progress gets a "stage" event on the first
    reasoning piece ("thinking") and on the first text piece ("writing"),
    the text as it arrives and the reasoning only when the model shows it
    live (reasoning_display "live"; otherwise it appears at the end).

    timing: {"total_ms": whole call, "first_ms": first piece of the answer
    or None when nothing arrived before the end (a full call)}.
    """
    started = clock()
    if on_progress is None or not target.stream:
        text, usage, reasoning = call_full(
            target, key, composed["system"], composed["messages"])
        return text, usage, reasoning, {"total_ms": _elapsed_ms(started, clock),
                                        "first_ms": None}
    live = LiveStream(mapping, on_progress)
    show_reasoning = target.reasoning_display == "live"
    first = []
    stages = []
    # A failure of the caller's callback is not a provider failure: it is
    # kept, nothing more is notified, and it is raised once the call ends
    # (call_live would report it as a network error).
    failed = []

    def delta(kind: str, piece: str) -> None:
        if not piece or failed:
            return
        if not first:
            first.append(_elapsed_ms(started, clock))
        try:
            stage = "thinking" if kind == LiveEvent.REASONING.value else "writing"
            if stage not in stages:
                stages.append(stage)
                on_progress(LiveEvent.STAGE.value, {"stage": stage})
            if kind == LiveEvent.REASONING.value and not show_reasoning:
                return
            live.delta(kind, piece)
        except Exception as error:  # noqa: BLE001 - raised again below
            failed.append(error)

    try:
        text, usage, reasoning = call_live(
            target, key, composed["system"], composed["messages"], delta)
    except ProviderError:
        if failed:
            raise failed[0] from None
        raise
    if failed:
        raise failed[0]
    live.finish()
    return text, usage, reasoning, {"total_ms": _elapsed_ms(started, clock),
                                    "first_ms": first[0] if first else None}


# Longest user note kept with a pull request review turn (characters).
MAX_PR_NOTE = 4000


def _pr_link(link) -> str:
    """The pull request link of a review request, kept with the turn for
    the chat only (it is never sent): "" unless it is a GitHub pull request
    or compare link."""
    from ..pr_review import parse_link
    link = str(link or "").strip()
    return link if len(link) <= 500 and parse_link(link) is not None else ""


def send_turn_api(chat, message, fragments, options, config, home,
                  provider=None, model=None, force=False,
                  store=None, on_progress=None, title=None, language=None,
                  pr_review=None) -> ApiResult:
    """Sends a turn to the model and saves the message and the (obfuscated) response.

    With leaks and force=False it does not send. Round-trip failure:
    ChatError. Provider error: ok=False with a generic message; the chat
    does not change.

    on_progress(kind, data): if given and the provider streams (on unless
    its entry sets "stream": false), the final call is streamed: it
    receives "stage" events, the text already RESTORED as it arrives and,
    when the model has "Reasoning: display" set to live, the reasoning
    too (live.LiveStream, see _call). Everything else (checks before
    calling, saving at the end, nothing changes if it fails midway) is
    the same. The response turn keeps meta["timing"] (see _call).

    pr_review: {"note": str} when the message is the pull request review
    request built by the composer; the turn keeps it (meta["pr_review"])
    so the chat shows the user's own words, not the long request.

    title: an auto_title.AutoTitle (first send of a new chat); right
    before the main call it launches the title request in parallel (only
    the obfuscated message and the alias names). The caller notifies with
    title.finish(ok) when the send is over.

    The chat's reasoning override (chat.reasoning_effort, chosen in the
    composer) replaces the model's default level for the main call; the
    title request keeps its own setting (auto_title.py).

    language: UI language of the system message (home holds its override).
    """
    options = options or Options()
    message = _validate_send(chat, message, fragments)
    try:
        target = resolve(config, provider, model)
        key = read_api_key(home, target.name, target.key_target)
    except ProviderError as error:
        return ApiResult(ok=False, report=Report(), error=error.payload())
    override = getattr(chat, "reasoning_effort", None)
    if override:
        target = dataclasses.replace(target, reasoning_effort=override)
    work = copy.deepcopy(chat)
    allowlist = _build_allowlist(work, options, fragments)
    composed = _compose(work, message, fragments, options, allowlist, language, home)
    report = composed["report"]
    base = dict(report=report, system=composed["system"], messages=composed["messages"],
                provider=target.name, model=target.model)
    if report.errors and not force:
        return ApiResult(ok=False, error=LEAKS_ERROR, **base)
    if title is not None:
        files = [alias for alias, _ in composed["plan"]["sent"]]
        title.start(target, key, composed["prompt_obf"], files, work, message, report)
    try:
        text, usage, reasoning, timing = _call(target, key, composed, work.mapping,
                                               on_progress)
    except ProviderError as error:
        return ApiResult(ok=False, error=error.payload(), **base)
    plan = composed["plan"]
    meta = {
        "new": plan["new"],
        "updated": plan["updated"],
        "unchanged": plan["unchanged"],
        "sent": plan["sent"],
        "provider": target.name,
        "model": target.model,
        "review": _saved_review(report),
    }
    if isinstance(pr_review, dict):
        meta["pr_review"] = {"note": str(pr_review.get("note") or "")[:MAX_PR_NOTE]}
        link = _pr_link(pr_review.get("link"))
        if link:
            meta["pr_review"]["link"] = link
    work.turns.append(Turn(n=len(work.turns) + 1, role="message", text=message,
                           at=now_iso(), meta=meta))
    response_meta = {"provider": target.name, "model": target.model}
    if usage:
        response_meta["tokens"] = dict(usage)
    if reasoning:
        response_meta["reasoning"] = _cap_reasoning(reasoning)
    response_meta["timing"] = timing
    work.turns.append(Turn(n=len(work.turns) + 1, role="response", text=text,
                           at=now_iso(), meta=response_meta))
    _commit(chat, work)
    if store is not None:
        store.save(chat)
    return ApiResult(ok=True, response=restore_response(text, chat.mapping,
                                                        BlockContext.for_chat(chat)),
                     tokens=dict(usage) if usage else None, **base)
