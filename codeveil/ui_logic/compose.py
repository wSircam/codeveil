"""Composer, draft chat, preview and live-event rules (small pure helpers).

Pure rules of the draft chat, the reasoning picker, the preview, live
events, block versions and the automatic title, so a UI does not copy
them. Strings come back as `Msg`.
"""

from __future__ import annotations

import bisect
import json
import re

from .messages import Msg, msg

REASONING_LEVELS = ("default", "low", "medium", "high")

# Reasons a changed file of a pull request is not sent (pr_review.SKIP_*),
# in the order the notice lists them, with the param and key of each line.
PR_SKIP_REASONS = (
    ("unsupported", "unsupported"),
    ("binary", "binary"),
    ("no_diff", "noDiff"),
    ("too_large", "tooLarge"),
    ("unreadable", "unreadable"),
)
PR_SKIPPED_SHOWN = 10


def pr_skipped_notice(skipped, limit=PR_SKIPPED_SHOWN):
    """Notice of the files a pull request review did not send, one line per
    reason (`prReview.skippedByReason`), or None when nothing was skipped.

    A reason it does not know is listed with the unreadable files. Each
    line shows at most `limit` paths, then "...".
    """
    known = {reason for reason, _param in PR_SKIP_REASONS}
    groups = {}
    for item in skipped or ():
        reason = str(item.get("reason") or "")
        if reason not in known:
            reason = "unreadable"
        groups.setdefault(reason, []).append(str(item.get("path") or ""))
    if not groups:
        return None
    params = {"count": sum(len(paths) for paths in groups.values())}
    for reason, param in PR_SKIP_REASONS:
        paths = groups.get(reason)
        if not paths:
            params[param] = ""
            continue
        shown = ", ".join(paths[:limit]) + (", ..." if len(paths) > limit else "")
        params[param] = msg("prReview.skip." + param, count=len(paths), files=shown)
    return Msg("prReview.skippedByReason", params)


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
        "terms": list(config.get("terms_txt") or []),
        "blocks": [],
        "turns": [],
        "tokens": None,
        "last_review": None,
        "new_pending": {},
        "new_named": {},
    }


def draft_data(chat) -> dict:
    """What the service needs to build the draft: terms and the
    reasoning level chosen in the composer; empty in a created chat
    (draftData)."""
    if not chat or not chat.get("draft"):
        return {}
    data = {"terms": list(chat.get("terms") or []),
            "reasoning_effort": chat.get("reasoning_effort") or None}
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


def preview_segments(data) -> list:
    """Segments of the final text: header, previous messages and the new
    message (previewSegments). Each is {key, title: Msg, text, open}."""
    messages = data.get("messages") or []
    if not messages:
        return [{"key": "new", "title": msg("preview.segmentNew"),
                 "text": data.get("markdown") or "", "open": True}]
    previous = "\n\n".join("=== %s ===\n%s" % (m.get("role"), m.get("content")) for m in messages[:-1])
    segments = [{"key": "header", "title": msg("preview.segmentHeader"),
                 "text": data.get("system") or "", "open": False}]
    if previous:
        segments.append({"key": "previous", "title": msg("preview.segmentPrevious"),
                         "text": previous, "open": False})
    segments.append({"key": "new", "title": msg("preview.segmentNew"),
                     "text": messages[-1].get("content") or "", "open": True})
    return segments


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
    more}]}], "parts": {segment key: [{text, leak}]}}. lines are 1-based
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
                places.append({"key": segment["key"], "title": segment["title"],
                               "lines": lines[:MAX_LEAK_LINES],
                               "more": max(0, len(lines) - MAX_LEAK_LINES)})
        found.append({"kind": kind, "value": value, "places": places})
    parts = {}
    for segment in segments:
        spans = spans_by_key.get(segment["key"])
        if spans:
            parts[segment["key"]] = _parts(segment.get("text") or "", _merge_spans(spans))
    return {"leaks": found, "parts": parts}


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
