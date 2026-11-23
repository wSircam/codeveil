"""Direct API mode in chats (simplified version).

The tool builds the obfuscated conversation and sends it itself to the
configured model (provider.py). It does not touch the work folder.

Conversation: a fixed system message (templates/system_api.md) and the
previous turns of the chat as user/assistant messages. The human
messages are re-obfuscated with the current map (transform_prose) on
every send; code travels already obfuscated. The new turn carries the
obfuscated prompt and each snippet as a ``` block with its alias file
name. From a turn marked rebuild=true the conversation starts over.
With summary=True the rebuild first asks the model for a summary of what
was discussed (templates/summary_api.md) and includes it in the rebuilt
message; it is kept in meta["summary"] of the rebuild turn.

Same safety net as in folder mode: round trip per fragment (it cannot
be forced) and leak scan over all the human text that goes out (without
force it is not sent). The response is stored obfuscated; it is
restored when served (response.py).
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections import OrderedDict
from dataclasses import dataclass, field

from .folder_mode import (
    _build_allowlist,
    _commit,
    _file_alias,
    _next_block_id,
    _scan_written_text,
    _validate_send,
)
from . import languages
from .languages import profiles
from .errors import LEAKS_ERROR, ErrorCode, error_payload
from .chats import (
    archived_error,
    STATUS_ACTIVE,
    BlockRecord,
    ChatError,
    Turn,
    normalize_text,
    now_iso,
)
from .obfuscate import Block, InputDoc, obfuscate
from .live import LiveStream
from .provider import ProviderError, call_full, read_api_key, resolve
from .provider_stream import call_live
from .report import check_roundtrip
from .response import restore_response
from .template import load_api_summary, load_api_system
from .views import report_view
from .textproc import Options, Report, transform_prose

NO_MESSAGE = "(no new message; review the files)"
NO_MESSAGE_REBUILD = (
    "(context rebuilt: resume the goal using the files above)"
)
SUMMARY_TITLE = "Summary of the previous conversation:"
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
    tokens_summary: dict = None


def _lang(alias: str) -> str:
    """Tag of the fenced block according to the extension ("" if it has none)."""
    if not languages.extension(alias):
        return ""
    language = languages.by_filename(alias)
    return language.id if language is not None else ""


def _fence(alias: str, code: str) -> str:
    """Fenced block with its alias file name on the previous line."""
    length = max([3] + [len(m) + 1 for m in BACKTICKS_RE.findall(code or "")])
    fence = "`" * length
    return "File: %s\n%s%s\n%s\n%s" % (alias, fence, _lang(alias), code, fence)


def _user_content(goal, message, sent, unchanged, empty, summary=None) -> str:
    """Text of a human turn as it travels (already obfuscated).

    summary: that of a rebuild with summary (obfuscated), after the goal.
    """
    parts = []
    if goal is not None and goal.strip():
        parts.append("Goal: " + goal.strip())
    if isinstance(summary, str) and summary.strip():
        parts.append(SUMMARY_TITLE + "\n" + summary.strip())
    parts.append((message or "").strip() or empty)
    for alias, code in sent:
        parts.append(_fence(alias, code))
    if unchanged:
        parts.append("Unchanged since the previous submission: " + ", ".join(unchanged))
    return "\n\n".join(parts)


def _append(messages: list, role: str, content: str) -> None:
    """Adds a message; two in a row with the same role are joined."""
    if messages and messages[-1]["role"] == role:
        messages[-1]["content"] += "\n\n" + content
    else:
        messages.append({"role": role, "content": content})


def _api_alias(base: str, number: int) -> str:
    """Second block of the same file: Cls1.kt #2."""
    return base if number <= 1 else "%s #%d" % (base, number)


def _apply_fragments(work, fragments, obf_blocks, allowlist, turn_n) -> dict:
    """Creates or updates blocks in the chat copy; classifies each one."""
    new, updated, unchanged, sent = [], [], [], []
    for fragment, obf in zip(fragments, obf_blocks):
        label = fragment.label or ""
        record = next(
            (r for r in work.blocks if r.filename_real == fragment.filename
             and r.label == label and not r.deleted),
            None,
        )
        if record is None:
            base = _file_alias(fragment.filename, work.mapping, allowlist)
            used = sum(
                1 for r in work.blocks
                if r.filename_real == fragment.filename and not r.deleted
            )
            record = BlockRecord(
                block_id=_next_block_id(work),
                filename_real=fragment.filename,
                label=label,
                file_alias=_api_alias(base, used + 1),
            )
            work.blocks.append(record)
            new.append(record.file_alias)
        else:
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
    """Previous turns as user/assistant messages since the last rebuild."""
    start = 0
    for index, turn in enumerate(work.turns):
        if turn.role == "message" and turn.meta.get("rebuild"):
            start = index
    messages = []
    for turn in work.turns[start:]:
        if turn.role == "message":
            first = not any(m["role"] == "user" for m in messages)
            rebuild = bool(turn.meta.get("rebuild"))
            content = _user_content(
                goal_obf if first else None,
                reobfuscate(turn.text),
                [tuple(item) for item in turn.meta.get("sent") or []],
                [] if rebuild else list(turn.meta.get("unchanged") or []),
                NO_MESSAGE_REBUILD if rebuild else NO_MESSAGE,
                turn.meta.get("summary") if rebuild else None,
            )
            _append(messages, "user", content)
        else:
            _append(messages, "assistant", turn.text or "")
    return messages


def _compose(work, message, fragments, options, allowlist, rebuild,
             with_summary=False, summary=None) -> dict:
    """Obfuscates, checks and builds the whole conversation on the copy.

    ChatError if the round trip fails (it cannot be forced). Mutates
    work: map and block versions of the new turn.

    Rebuild with with_summary: also builds "summary_request" (the history
    as it would travel today plus the summary instruction) and includes
    it in the leak scan. summary (obfuscated, already obtained) goes in
    the rebuilt message and is also scanned.
    """
    doc = InputDoc(
        prompt=message,
        blocks=[Block(f.filename, f.code) for f in fragments],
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
    messages = [] if rebuild else _history(work, goal_obf, reobfuscate)
    summary_request = None
    if rebuild and with_summary:
        summary_request = _history(work, goal_obf, reobfuscate)
        if summary_request:
            _append(summary_request, "user", load_api_summary())
        else:
            summary_request = None
    sent = plan["sent"]
    if rebuild:
        sent = [
            [r.file_alias, r.last_version().obf_text]
            for r in work.blocks if not r.deleted and r.versions
        ]
    first = not any(m["role"] == "user" for m in messages)
    _append(messages, "user", _user_content(
        goal_obf if first else None,
        result.doc.prompt,
        sent,
        [] if rebuild else plan["unchanged"],
        NO_MESSAGE_REBUILD if rebuild else NO_MESSAGE,
        summary if rebuild else None,
    ))
    system = load_api_system(profiles.for_chat(work))
    output = "\n\n".join([system] + [m["content"] for m in messages if m["role"] == "user"])
    if summary_request:
        output += "\n\n" + "\n\n".join(
            m["content"] for m in summary_request if m["role"] == "user"
        )
    report = result.report
    _scan_written_text(output, work, message, report, prose_report)
    plan["sent"] = sent
    return {"report": report, "system": system, "messages": messages, "plan": plan,
            "summary_request": summary_request, "prompt_obf": result.doc.prompt}


def render_conversation(system: str, messages: list) -> str:
    """Readable text of what is sent (preview)."""
    parts = ["=== system ===\n" + system]
    for message in messages:
        parts.append("=== %s ===\n%s" % (message["role"], message["content"]))
    return "\n\n".join(parts)


def _validate(chat, message, fragments, rebuild) -> str:
    """Send validation; a rebuild can go without a message or snippets."""
    if rebuild and not (message or "").strip() and not fragments:
        if chat.status != STATUS_ACTIVE:
            raise archived_error()
        return ""
    return _validate_send(chat, message, fragments)


MAX_REASONING = 200 * 1024
REASONING_NOTICE = "\n[... reasoning truncated ...]"


def _cap_reasoning(reasoning: str) -> str:
    """Size cap of the stored reasoning (200 KB), with a notice."""
    if len(reasoning.encode("utf-8")) <= MAX_REASONING:
        return reasoning
    cut = reasoning.encode("utf-8")[:MAX_REASONING].decode("utf-8", "ignore")
    return cut + REASONING_NOTICE


MAX_SUMMARY = 64 * 1024
SUMMARY_NOTICE = "\n[... summary truncated ...]"

# Summaries already paid for and not yet used (in process memory): if the
# rebuild does not go through (leaks without force, provider error on the
# second call), the retry with the SAME request reuses the summary
# instead of paying for it again. The key is a hash of the exact request
# (chat, provider, model, system and messages): if the history changes,
# it is requested again. Restarting the server empties it.
MAX_PENDING_SUMMARIES = 16
_PENDING_SUMMARIES = OrderedDict()


def _summary_key(chat_id, target, system, messages) -> str:
    data = json.dumps([chat_id, target.name, target.model, system, messages],
                      sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(data.encode("ascii")).hexdigest()


def _summary_error(error) -> dict:
    """Error payload when the summary call fails (the chat did not change).
    A provider HTTP error is passed through unmodified."""
    if error.code == ErrorCode.PROVIDER_ERROR:
        return error.payload()
    return error_payload(
        ErrorCode.SUMMARY_FAILED,
        "could not get the summary (the chat did not change): " + str(error),
        {"reason_code": error.code})


def _save_pending_summary(key, summary, usage) -> None:
    _PENDING_SUMMARIES[key] = (summary, dict(usage) if usage else None)
    _PENDING_SUMMARIES.move_to_end(key)
    while len(_PENDING_SUMMARIES) > MAX_PENDING_SUMMARIES:
        _PENDING_SUMMARIES.popitem(last=False)


def _cap_summary(summary: str) -> str:
    """Size cap of the stored summary (64 KB), with a notice."""
    summary = (summary or "").strip()
    if len(summary.encode("utf-8")) <= MAX_SUMMARY:
        return summary
    cut = summary.encode("utf-8")[:MAX_SUMMARY].decode("utf-8", "ignore")
    return cut + SUMMARY_NOTICE


def _get_summary(chat, target, key, system, request):
    """(obfuscated summary, usage, key): from the cache or from a new call.

    ProviderError if the call fails (nothing changes).
    """
    cache_key = _summary_key(chat.id, target, system, request)
    saved = _PENDING_SUMMARIES.get(cache_key)
    if saved is not None:
        return saved[0], saved[1], cache_key
    text, usage, _ = call_full(target, key, system, request)
    summary = _cap_summary(text)
    _save_pending_summary(cache_key, summary, usage)
    return summary, usage, cache_key


def preview_turn_api(chat, message, fragments, options=None, rebuild=False) -> ApiResult:
    """Preview: exactly what would be sent, without effects."""
    options = options or Options()
    message = _validate(chat, message, fragments, rebuild)
    work = copy.deepcopy(chat)
    allowlist = _build_allowlist(work, options, fragments)
    try:
        composed = _compose(work, message, fragments, options, allowlist, rebuild)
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
    )


MAX_REVIEW_ITEMS = 200


def _saved_review(report) -> dict:
    """Review report to store in the turn meta (the right panel shows it
    per chat). Same dict the page already receives, with the lists capped;
    only names that are already in the chat map and generic messages,
    nothing from the user text."""
    view = report_view(report)
    for key in ("new_in_prompt", "plain_words_matching", "declared_but_kept",
                "errors", "warnings"):
        view[key] = view[key][:MAX_REVIEW_ITEMS]
    view["kept"] = {cat: items[:MAX_REVIEW_ITEMS]
                    for cat, items in view["kept"].items()}
    return view


def _call(target, key, composed, mapping, on_progress):
    """Final call to the model: live if the model asks for it and there
    is someone to notify; otherwise the usual full call."""
    if on_progress is None or target.reasoning_display != "live":
        return call_full(target, key, composed["system"], composed["messages"])
    live = LiveStream(mapping, on_progress)
    result = call_live(target, key, composed["system"], composed["messages"],
                       live.delta)
    live.finish()
    return result


def send_turn_api(chat, message, fragments, options, config, home,
                  provider=None, model=None, force=False, rebuild=False,
                  store=None, summary=False, on_progress=None, title=None) -> ApiResult:
    """Sends a turn to the model and saves the message and the (obfuscated) response.

    With leaks and force=False it does not send. Round-trip failure:
    ChatError. Provider error: ok=False with a generic message; the chat
    does not change. Never writes to workspace_root.

    rebuild with summary=True: first asks for the summary of what was
    discussed (same system, current history and summary instruction); if
    that call fails, nothing changes. Then it does the rebuild with the
    summary in the rebuilt message (meta["summary"], meta["tokens_summary"]).

    on_progress(kind, data): if given and the model has "Reasoning:
    display" set to live, the final call (not the summary one) is
    streamed and receives the reasoning and the text already RESTORED as
    they arrive (live.LiveStream). Everything else (checks before
    calling, saving at the end, nothing changes if it fails midway) is
    the same.

    title: an auto_title.AutoTitle (first send of a new chat); right
    before the main call it launches the title request in parallel (only
    the obfuscated message and the alias names). The caller notifies with
    title.finish(ok) when the send is over.
    """
    options = options or Options()
    message = _validate(chat, message, fragments, rebuild)
    try:
        target = resolve(config, provider, model)
        key = read_api_key(home, target.name)
    except ProviderError as error:
        return ApiResult(ok=False, report=Report(), error=error.payload())
    with_summary = bool(rebuild and summary)
    work = copy.deepcopy(chat)
    allowlist = _build_allowlist(work, options, fragments)
    composed = _compose(work, message, fragments, options, allowlist, rebuild,
                        with_summary=with_summary)
    report = composed["report"]
    base = dict(report=report, system=composed["system"], messages=composed["messages"],
                provider=target.name, model=target.model)
    if report.errors and not force:
        return ApiResult(ok=False, error=LEAKS_ERROR, **base)
    summary_text = summary_usage = summary_key = None
    if composed["summary_request"]:
        try:
            summary_text, summary_usage, summary_key = _get_summary(
                chat, target, key, composed["system"], composed["summary_request"])
        except ProviderError as error:
            return ApiResult(ok=False, error=_summary_error(error), **base)
        # Composed again on a clean copy, now with the summary inside the
        # rebuilt message (and in the leak scan).
        work = copy.deepcopy(chat)
        allowlist = _build_allowlist(work, options, fragments)
        composed = _compose(work, message, fragments, options, allowlist, rebuild,
                            with_summary=True, summary=summary_text)
        report = composed["report"]
        base = dict(report=report, system=composed["system"],
                    messages=composed["messages"],
                    provider=target.name, model=target.model)
        if report.errors and not force:
            return ApiResult(ok=False, error=LEAKS_ERROR, **base)
    if title is not None and not rebuild:
        files = [alias for alias, _ in composed["plan"]["sent"]]
        title.start(target, key, composed["prompt_obf"], files, work, message, report)
    try:
        text, usage, reasoning = _call(target, key, composed, work.mapping, on_progress)
    except ProviderError as error:
        return ApiResult(ok=False, error=error.payload(), **base)
    plan = composed["plan"]
    meta = {
        "new": plan["new"],
        "updated": plan["updated"],
        "unchanged": plan["unchanged"],
        "sent": plan["sent"],
        "rebuild": bool(rebuild),
        "provider": target.name,
        "model": target.model,
        "review": _saved_review(report),
    }
    if summary_text is not None:
        meta["summary"] = summary_text
        if summary_usage:
            meta["tokens_summary"] = dict(summary_usage)
    work.turns.append(Turn(n=len(work.turns) + 1, role="message", text=message,
                           at=now_iso(), meta=meta))
    response_meta = {"provider": target.name, "model": target.model}
    if usage:
        response_meta["tokens"] = dict(usage)
    if reasoning:
        response_meta["reasoning"] = _cap_reasoning(reasoning)
    work.turns.append(Turn(n=len(work.turns) + 1, role="response", text=text,
                           at=now_iso(), meta=response_meta))
    _commit(chat, work)
    if summary_key is not None:
        _PENDING_SUMMARIES.pop(summary_key, None)
    if store is not None:
        store.save(chat)
    return ApiResult(ok=True, response=restore_response(text, chat.mapping),
                     tokens=dict(usage) if usage else None,
                     tokens_summary=dict(summary_usage) if summary_usage else None, **base)
