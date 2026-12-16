"""Composer, draft chat, preview and live-event rules (small pure helpers).

Pure rules of the draft chat, the reasoning picker, the preview, live
events, block versions and the automatic title, so a UI does not copy
them. Strings come back as `Msg`.
"""

from __future__ import annotations

import bisect
import json
import re

from .. import languages as _languages
from .messages import Msg, msg

REASONING_LEVELS = ("default", "low", "medium", "high")

# Reasons a changed file of a pull request is not sent (pr_review.SKIP_*)
# and the key of the explanation shown for each in the Context panel.
PR_SKIP_REASONS = {
    "unsupported": "prReview.why.unsupported",
    "binary": "prReview.why.binary",
    "no_diff": "prReview.why.noDiff",
    "too_large": "prReview.why.tooLarge",
    "unreadable": "prReview.why.unreadable",
    "removed": "prReview.why.removed",
}


def pr_skipped_items(skipped) -> list:
    """Rows of the "Not sent" list of the Context panel, in diff order:
    {path, name, reason, why}. A reason this version does not know is
    explained as unreadable."""
    items = []
    for item in skipped or ():
        path = str(item.get("path") or "")
        reason = str(item.get("reason") or "")
        if reason not in PR_SKIP_REASONS:
            reason = "unreadable"
        items.append({"path": path, "name": path.rsplit("/", 1)[-1], "reason": reason,
                      "why": msg(PR_SKIP_REASONS[reason])})
    return items


# ---------------------------------------------------------------------------
# Draft chat and reasoning
# ---------------------------------------------------------------------------

def draft_chat(config=None) -> dict:
    """A draft chat shaped like a chat view, id "new", provisional title
    and personal terms preloaded. It does not exist on
    disk: the service creates it on the first send that goes well
    (draftChat)."""
    config = config or {}
    return {
        "id": "new",
        "draft": True,
        "title": "New chat",
        "title_auto": True,
        "goal": "",
        "status": "active",
        "reasoning_effort": None,
        "library_packs": [],
        "packs_on": [],
        "packs_off": [],
        "library_conflicts": {},
        "terms": list(config.get("terms_txt") or []),
        "blocks": [],
        "turns": [],
        "tokens": None,
        "last_review": None,
        "new_pending": {},
        "new_named": {},
    }


def draft_data(chat) -> dict:
    """What the service needs to build the draft: terms, the reasoning
    level and the library packs turned on or off in the composer; empty
    in a created chat (draftData)."""
    if not chat or not chat.get("draft"):
        return {}
    data = {"terms": list(chat.get("terms") or []),
            "reasoning_effort": chat.get("reasoning_effort") or None,
            "packs_on": list(chat.get("packs_on") or []),
            "packs_off": list(chat.get("packs_off") or [])}
    if isinstance(chat.get("fork"), dict):
        # A fork draft starts with the history of its source chat.
        data["fork"] = dict(chat["fork"])
    return data


def model_value(provider, model_id) -> str:
    """Selector value of a model: provider and id joined by NUL (the format
    the model selector uses); see split_model_value."""
    return "%s\x00%s" % (provider, model_id)


def split_model_value(value) -> dict:
    """{"provider", "model"} from a selector value; both None if empty
    (chosenModel)."""
    if not value:
        return {"provider": None, "model": None}
    cut = value.find("\x00")
    return {"provider": value[:cut], "model": value[cut + 1:]}


def model_id(model) -> str:
    """Id of a model that may be a plain string or a dict (modelId)."""
    if isinstance(model, str):
        return model
    return str(model["id"]) if model and model.get("id") else ""


def model_options(config) -> list:
    """Options of the model selector: [{value, label, short}] with
    "provider / name" labels and the bare model name as `short` (narrow
    toolbar); empty without providers (fillModelSelector)."""
    options = []
    for provider in (config or {}).get("providers") or []:
        for model in provider.get("models") or []:
            ident = model_id(model)
            name = (model.get("name") if isinstance(model, dict) else None) or ident
            options.append({"value": model_value(provider["name"], ident),
                            "label": "%s / %s" % (provider["name"], name),
                            "short": str(name)})
    return options


def default_model_value(config) -> str | None:
    """Selector value of the configured default model if it is listed."""
    default = (config or {}).get("default_model") or {}
    if not default.get("provider"):
        return None
    value = model_value(default["provider"], default.get("model") or "")
    return value if any(o["value"] == value for o in model_options(config)) else None


def model_data(config, chosen):
    """Config dict of the chosen model ({provider, model}; with no choice
    the default one), or None (modelData)."""
    config = config or {}
    wanted = chosen if chosen and chosen.get("provider") else (config.get("default_model") or {})
    for provider in config.get("providers") or []:
        if provider.get("name") == wanted.get("provider"):
            for model in provider.get("models") or []:
                if isinstance(model, dict) and model.get("id") == wanted.get("model"):
                    return model
            return None
    return None


def is_live_model(config, chosen) -> bool:
    """True if the model shows its reasoning live (isLiveModel)."""
    model = model_data(config, chosen)
    return bool(model) and model.get("reasoning_display") == "live"


def model_default_level(config, chosen) -> str:
    """Reasoning level set in Settings for the chosen model, or "default"
    (modelDefaultLevel)."""
    model = model_data(config, chosen)
    level = model.get("reasoning_effort") if model else None
    return level if level in REASONING_LEVELS[1:] else "default"


def chat_reasoning_value(chat) -> str:
    """Picker value for a chat: its override or "default"
    (chatReasoningValue)."""
    level = (chat or {}).get("reasoning_effort")
    return level if level in REASONING_LEVELS[1:] else "default"


def reasoning_option_text(level: str, model_level: str) -> Msg:
    """Label of a picker option; "Default" names the model's level when it
    asks for one, e.g. "Default (high)" (reasoningOptionText)."""
    if level != "default":
        return msg("reasoning." + level)
    if model_level and model_level != "default":
        return msg("reasoning.defaultWith", level=msg("reasoning." + model_level))
    return msg("reasoning.default")


# ---------------------------------------------------------------------------
# Sending and preview
# ---------------------------------------------------------------------------

def restored_text(current, sent) -> str:
    """Text left in the box when a send that did not go out comes back: the
    sent one and, below, what was written meanwhile (restoredText)."""
    if not current or not current.strip():
        return sent or ""
    if not sent or current == sent:
        return current
    return sent + "\n\n" + current


# Parts of the new message that go in its own box ("new"): the rest are
# the pull request request ("pr") and one box per file ("file:<alias>").
_MESSAGE_KINDS = ("goal", "text", "unchanged")
SIDES = ("base", "head")


def file_title(alias: str, real: str) -> str:
    """Title of a file box: the real name that stays here and, when it
    differs, the alias the AI sees ("MainActivity.java \u2192 Cls1.java")."""
    if real and real != alias:
        return "%s \u2192 %s" % (real, alias)
    return alias


def _file_segment(part: dict) -> dict:
    """Box of one file of the message: its code as sent, alias, real name,
    side (base/head of a pull request, else "") and folder (local)."""
    label = str(part.get("label") or "")
    side, _, folder = label.partition("/")
    if side not in SIDES:
        side, folder = "", label
    alias = str(part.get("alias") or "")
    real = str(part.get("real") or "")
    # Language of the code, for its syntax colors: from the real name, else
    # the alias (both keep the extension).
    language = _languages.by_filename(real) or _languages.by_filename(alias.split(" ")[0])
    return {"key": "file:" + alias, "title": msg("preview.segmentFile"),
            "text": str(part.get("code") or ""), "open": False,
            "file": {"alias": alias, "real": real, "name": file_title(alias, real),
                     "side": side, "folder": folder, "labels": [label],
                     "language": language.id if language else ""}}


def _file_segments(parts) -> list:
    """One box per changed file: the before and after parts of the same
    pull request file (same real name and folder, one after the other) go
    in one box with side "both", their texts joined as they travel."""
    out = []
    for part in parts:
        segment = _file_segment(part)
        info = segment["file"]
        last = out[-1]["file"] if out else None
        if (last and last["side"] == "base" and info["side"] == "head"
                and last["real"] == info["real"] and last["folder"] == info["folder"]):
            base = out[-1]["text"]
            out[-1]["text"] = base + "\n\n" + segment["text"]
            last["side"] = "both"
            # Each side alone (its place in the joined text), for the box's
            # Before / After / Side by side views.
            last["sides"] = [{"side": "base", "start": 0, "text": base},
                             {"side": "head", "start": len(base) + 2, "text": segment["text"]}]
            last["labels"] = last["labels"] + info["labels"]
            continue
        out.append(segment)
    return out


def _new_segments(data, title_key: str) -> list:
    """The new message: one box with the user's words (goal and the list
    of unchanged files included), the pull request request in its own box
    and one box per file, from data["layout"]. Without a layout (an older
    result) the whole message is one box."""
    messages = data.get("messages") or []
    layout = data.get("layout") or []
    whole = (messages[-1].get("content") or "") if messages else (data.get("markdown") or "")
    if not layout:
        return [{"key": "new", "title": msg(title_key), "text": whole, "open": True}]
    text = "\n\n".join(p.get("text") or "" for p in layout if p.get("kind") in _MESSAGE_KINDS)
    segments = [{"key": "new", "title": msg(title_key), "text": text, "open": True}]
    for part in layout:
        if part.get("kind") == "pr":
            segments.append({"key": "pr", "title": msg("preview.segmentPr"),
                             "text": part.get("text") or "", "open": False})
    segments.extend(_file_segments(p for p in layout if p.get("kind") == "file"))
    return segments


def preview_segments(data, title_key: str = "preview.segmentNew") -> list:
    """Segments of the final text: header, previous messages and the new
    message split in parts (_new_segments). Each is {key, title: Msg,
    text, open}; a file box also has "file" (alias, real name, side,
    folder). title_key names the new message box."""
    messages = data.get("messages") or []
    if not messages:
        return _new_segments(data, title_key)
    previous = "\n\n".join("=== %s ===\n%s" % (m.get("role"), m.get("content")) for m in messages[:-1])
    segments = [{"key": "header", "title": msg("preview.segmentHeader"),
                 "text": data.get("system") or "", "open": False}]
    if previous:
        segments.append({"key": "previous", "title": msg("preview.segmentPrevious"),
                         "text": previous, "open": False})
    return segments + _new_segments(data, title_key)


# ---------------------------------------------------------------------------
# Leaks in the preview text
# ---------------------------------------------------------------------------

LEAK_KINDS = ("name", "term", "url", "email", "ip", "host")
# Line numbers listed per leak and segment; the rest is counted.
MAX_LEAK_LINES = 10
# Highlighted spans per segment (a huge text stays plain past this).
MAX_LEAK_SPANS = 500


def _leak_pattern(kind: str, value: str):
    """Regex that finds one leak in the text the way the scan saw it: a
    name as a whole word (case matters), a term as a substring and a host
    as a whole word (any case), the rest literally."""
    escaped = re.escape(value)
    if kind == "name":
        return re.compile(r"(?<!\w)" + escaped + r"(?!\w)")
    if kind == "term":
        return re.compile(escaped, re.IGNORECASE)
    if kind == "host":
        return re.compile(r"(?<![\w.-])" + escaped + r"(?![\w-])", re.IGNORECASE)
    return re.compile(escaped)


def _merge_spans(spans: list) -> list:
    """Sorted spans with the overlapping ones joined."""
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def _parts(text: str, spans: list) -> list:
    """The text cut into [{text, leak}] at the spans."""
    parts = []
    position = 0
    for start, end in spans:
        if start > position:
            parts.append({"text": text[position:start], "leak": False})
        parts.append({"text": text[start:end], "leak": True})
        position = end
    if position < len(text):
        parts.append({"text": text[position:], "leak": False})
    return parts


def leak_spots(segments: list, leaks) -> dict:
    """Where each leak is in the preview segments (from preview_segments).

    Returns {"leaks": [{kind, value, places: [{key, title: Msg, lines,
    more, name?}]}], "parts": {segment key: [{text, leak}]}, "counts":
    {segment key: highlighted spans}}. name is the file box's title
    (alias and real name) when the leak is in a file. lines are 1-based
    line numbers inside the segment (at most MAX_LEAK_LINES, more counts
    the rest); a segment without leaks has no entry in parts. A leak that
    is not found in any segment keeps an empty places list.
    """
    found = []
    spans_by_key = {}
    newlines = {}
    for segment in segments:
        text = segment.get("text") or ""
        newlines[segment["key"]] = [i for i, char in enumerate(text) if char == "\n"]
    for item in leaks or []:
        kind = str((item or {}).get("kind") or "")
        value = str((item or {}).get("value") or "")
        if kind not in LEAK_KINDS or not value:
            continue
        pattern = _leak_pattern(kind, value)
        places = []
        for segment in segments:
            text = segment.get("text") or ""
            lines = []
            for match in pattern.finditer(text):
                spans = spans_by_key.setdefault(segment["key"], [])
                if len(spans) < MAX_LEAK_SPANS:
                    spans.append((match.start(), match.end()))
                line = bisect.bisect_left(newlines[segment["key"]], match.start()) + 1
                if not lines or lines[-1] != line:
                    lines.append(line)
            if lines:
                place = {"key": segment["key"], "title": segment["title"],
                         "lines": lines[:MAX_LEAK_LINES],
                         "more": max(0, len(lines) - MAX_LEAK_LINES)}
                if segment.get("file"):
                    place["name"] = segment["file"]["name"]
                places.append(place)
        found.append({"kind": kind, "value": value, "places": places})
    parts = {}
    counts = {}
    for segment in segments:
        spans = spans_by_key.get(segment["key"])
        if spans:
            parts[segment["key"]] = _parts(segment.get("text") or "", _merge_spans(spans))
            counts[segment["key"]] = len(spans)
    return {"leaks": found, "parts": parts, "counts": counts}


# ---------------------------------------------------------------------------
# Live streaming events
# ---------------------------------------------------------------------------

def split_lines(buffer: str) -> dict:
    """Complete lines of an NDJSON buffer and what is left (splitLines)."""
    parts = buffer.split("\n")
    rest = parts.pop()
    return {"lines": [line for line in parts if line.strip()], "rest": rest}


def apply_event(current: str, event: dict) -> str:
    """Accumulated text after an {append} or {full} event (applyEvent)."""
    if isinstance(event.get("full"), str):
        return event["full"]
    return current + (event["append"] if isinstance(event.get("append"), str) else "")


def parse_event(line: str):
    """One NDJSON line as a dict, or None if it is not valid JSON."""
    try:
        event = json.loads(line)
    except ValueError:
        return None
    return event if isinstance(event, dict) else None


# ---------------------------------------------------------------------------
# Block versions
# ---------------------------------------------------------------------------

def version_label(version) -> Msg | str:
    """"v2 - message 3" (a Msg) or only "v2" without a message (versionLabel)."""
    if version.get("message"):
        return msg("block.versionMessage", n=version.get("n"), message=version["message"])
    return "v%s" % version.get("n")


def view_lines(version, view: str) -> list:
    """Lines to show in a block view (code, sent or changes):
    [{kind, text}]. In "changes" the +/- prefix goes in the text so color
    is not the only cue; a "skip" line keeps its service text in
    `server_text` (the UI translates it)."""
    if not version:
        return []
    if view == "sent":
        return [{"kind": "", "text": version.get("sent") or ""}]
    if view == "changes" and version.get("changes"):
        lines = []
        for change in version["changes"]:
            kind = change.get("type")
            if kind == "added":
                lines.append({"kind": "added", "text": "+ " + change["text"]})
            elif kind == "removed":
                lines.append({"kind": "removed", "text": "- " + change["text"]})
            elif kind == "skip":
                lines.append({"kind": "skip", "text": "  ... ", "server_text": change["text"]})
            else:
                lines.append({"kind": "", "text": "  " + change["text"]})
        return lines
    return [{"kind": "", "text": version.get("code") or ""}]


def view_text(version, view: str) -> str:
    """Text of the current view for "Copy" (viewText); a skip line is
    copied with its raw service text."""
    return "\n".join(line["text"] + line.get("server_text", "") for line in view_lines(version, view))


# ---------------------------------------------------------------------------
# Automatic title
# ---------------------------------------------------------------------------

def auto_title_on(config) -> bool:
    """False when "Name new chats automatically" is off: the service then
    asks for no title, so there is nothing to wait for (autoTitleOn)."""
    return not config or config.get("auto_title") is not False
