"""Timeline rows of a chat, without Qt: the chat view turned into the
plain rows TimelineModel shows (user bubbles, AI responses with their
markdown and code parts, sent files, send summaries and errors), and the
worker that loads a chat view with the files each message sent.

Used by codeveil.desktop.bridge.timeline."""

from __future__ import annotations

from ..rendering.markdown import blocks_from_segments, parse_markdown, to_rich_text
from . import attachments as att
from .errors import error_display
from .server_texts import match_server_text


def server_text(text) -> dict:
    """{"key", "params"} for a known fixed service text, else {"text"}."""
    found = match_server_text(text)
    if found is None:
        return {"text": "" if text is None else str(text)}
    return {"key": found[0], "params": found[1]}


def send_summary_view(summary) -> dict:
    """The "N new, N updated, N unchanged" line under a message; empty (so
    nothing is shown) when every count is 0, as in a message with no files."""
    if not summary:
        return {}
    view = server_text(summary)
    if view.get("key") == "server.sendSummary" and not any(view["params"].values()):
        return {}
    return view


def error_view(error, retryable: bool = True) -> dict:
    """What QML needs to show an error: the display message of
    ``ui_logic.errors.error_display`` ({"key", "params", "verbatim"?},
    translated by Msg.tr; provider messages stay verbatim) plus
    "retryable" (False hides Retry on a failed send bubble)."""
    view = dict(error_display(error) or {"key": "error.unknown", "params": {}})
    view["retryable"] = bool(retryable)
    return view


def code_part(segment, index: int, entries=None) -> dict:
    """A code part of a response: the code, raw tag and file name, the
    segment index (-1 when unknown: no language selector) and the block's
    language for the header (ui_logic.attachments.block_language_state)."""
    entries = entries if entries is not None else att.language_entries()
    state = att.block_language_state(segment, entries)
    return {"type": "code", "lang": str(segment.get("lang") or ""),
            "name": str(segment.get("name") or ""), "code": str(segment.get("code") or ""),
            "index": index, "language": state["language"], "variant": state["variant"],
            "source": state["source"], "auto": state["auto"], "unknown": state["unknown"]}


def sent_file_names(chat) -> tuple:
    """Names of the files the chat sent (real and display names), tinted in
    the answers' prose."""
    names = []
    for block in (chat or {}).get("blocks") or []:
        if block.get("deleted"):
            continue
        for name in (block.get("filename_real"),
                     att.display_name(block.get("filename_real"), block.get("label"))):
            if name and name not in names:
                names.append(str(name))
    return tuple(names)


def response_parts(turn, entries=None, tint=()) -> list:
    """Body of a response: consecutive non-code blocks joined into one rich
    text part (to_rich_text, never raw input) and code blocks apart. A code
    block carries its segment index (the position in the turn's segments,
    the key of set_block_language) and its language."""
    entries = entries if entries is not None else att.language_entries()
    if turn.get("segments") is not None:
        blocks = []
        for index, segment in enumerate(turn.get("segments") or []):
            if segment.get("type") == "code":
                blocks.append(dict(code_part(segment, index, entries), type="code_block"))
            else:
                blocks.extend(blocks_from_segments([segment]))
    else:
        blocks = parse_markdown(turn.get("text") or "")
    parts: list = []
    pending: list = []

    def flush() -> None:
        if pending:
            parts.append({"type": "rich", "html": to_rich_text(pending, tint)})
            pending.clear()

    for block in blocks:
        if block.get("type") == "code_block":
            flush()
            parts.append(dict(block, type="code"))
        else:
            pending.append(block)
    flush()
    return parts


_SENT_SIDE_KEYS = {("base", "head"): ["context.sideBase", "context.sideHead"],
                   ("head",): ["context.sideAdded"], ("base",): ["context.sideRemoved"]}


def sent_files(labels) -> list:
    """The files of a sent message, one entry each: [{"name", "sideKeys"}].
    The base/ and head/ pieces of one pull request file share an entry
    (named without the side), tagged Before + After, New or Removed; any
    other label is its own entry with no tags."""
    out, by_name = [], {}
    for label in labels or []:
        label = str(label)
        side, _, name = label.partition("/")
        if side not in ("base", "head") or not name:
            out.append({"name": label, "sides": []})
            continue
        entry = by_name.get(name)
        if entry is None:
            entry = by_name[name] = {"name": name, "sides": []}
            out.append(entry)
        if side not in entry["sides"]:
            entry["sides"].append(side)
    for entry in out:
        sides = tuple(sorted(entry.pop("sides"), key=("base", "head").index))
        entry["sideKeys"] = list(_SENT_SIDE_KEYS.get(sides, []))
    return out


def pr_summary(files) -> dict:
    """The line under a pull request review message: how many files went
    (the server's new/updated count counts each side apart)."""
    return {"key": "timeline.prFiles", "params": {"count": len(files)}}


def build_entries(chat, fragments=None) -> list:
    """Rows of TimelineModel for a ChatView. fragments: message turn n ->
    labels of the fragments sent with it."""
    entries = att.language_entries()
    tint = sent_file_names(chat)
    rows = []
    responses = 0
    for turn in (chat or {}).get("turns") or []:
        n = int(turn.get("n") or 0)
        if turn.get("role") == "response":
            responses += 1
            rows.append({
                "key": "t%d" % n, "kind": "response", "turn": n, "number": responses,
                "modelName": str(turn.get("model") or ""),
                "reasoning": str(turn.get("reasoning") or ""),
                "notices": [server_text(text) for text in turn.get("warnings") or []],
                "parts": response_parts(turn, entries, tint),
                "text": str(turn.get("text") or ""),
            })
        else:
            summary = turn.get("summary") or ""
            labels = list((fragments or {}).get(n, []))
            files = sent_files(labels)
            pr = bool(turn.get("pr_review"))
            rows.append({
                "key": "t%d" % n, "kind": "message", "turn": n,
                "text": str(turn.get("text") or ""),
                "prReview": pr,
                "prLink": str(turn.get("pr_link") or ""),
                "summary": pr_summary(files) if pr and files else send_summary_view(summary),
                "fragments": labels,
                "files": files,
            })
    return rows


def load_view(service, chat_id: str):
    """Worker: the chat view and the fragment labels of each message turn
    (from the block versions: a version records the turn that sent it)."""
    chat = service.load_chat(chat_id)
    fragments: dict = {}
    for summary in chat.get("blocks") or []:
        block = service.block(chat_id, summary["block_id"])
        label = att.display_name(block.get("filename_real") or summary.get("filename_real"),
                                 block.get("label") or summary.get("label"))
        for version in block.get("versions") or []:
            names = fragments.setdefault(int(version.get("turn") or 0), [])
            if label and label not in names:
                names.append(label)
    return {"chat": chat, "fragments": fragments}
