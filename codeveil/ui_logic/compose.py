"""Composer, draft chat, preview and live-event rules (small pure helpers).

Port of the pure parts of web/chats.js (draft chat, reasoning picker),
preview.js, live.js, blocks.js and title.js, so a second UI does not copy
them. Strings come back as `Msg`.
"""

from __future__ import annotations

import json

from .messages import Msg, msg

REASONING_LEVELS = ("default", "low", "medium", "high")


# ---------------------------------------------------------------------------
# Draft chat and reasoning (chats.js)
# ---------------------------------------------------------------------------

def draft_chat(config=None) -> dict:
    """A draft chat shaped like a chat view, id "new", provisional title,
    default profile and personal terms preloaded. It does not exist on
    disk: the server creates it on the first send that goes well
    (draftChat)."""
    config = config or {}
    return {
        "id": "new",
        "draft": True,
        "title": "New chat",
        "title_auto": True,
        "goal": "",
        "profile": config.get("default_profile") or "android",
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
    """What the server needs to build the draft: profile, terms and the
    reasoning level chosen in the composer; empty in a created chat
    (draftData)."""
    if not chat or not chat.get("draft"):
        return {}
    return {"profile": chat.get("profile"), "terms": list(chat.get("terms") or []),
            "reasoning_effort": chat.get("reasoning_effort") or None}


def model_value(provider, model_id) -> str:
    """Selector value of a model: provider and id joined by NUL (the format
    the web selector used); see split_model_value."""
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
    """Options of the model selector: [{value, label}] with
    "provider / name" labels; empty without providers (fillModelSelector)."""
    options = []
    for provider in (config or {}).get("providers") or []:
        for model in provider.get("models") or []:
            ident = model_id(model)
            name = (model.get("name") if isinstance(model, dict) else None) or ident
            options.append({"value": model_value(provider["name"], ident),
                            "label": "%s / %s" % (provider["name"], name)})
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
# Sending and preview (preview.js)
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


def preload_terms(chat, config) -> list:
    """Terms preloaded in the preview: chat terms, then terms.txt, then
    user.txt, without repeats (preloadTerms)."""
    terms = []
    for term in list((chat or {}).get("terms") or []) + list((config or {}).get("terms_txt") or []) \
            + list((config or {}).get("user_txt") or []):
        if term and term not in terms:
            terms.append(term)
    return terms


def match_context(text, position, length) -> str:
    """Up to 20 characters around a match, the match in brackets
    (matchContext)."""
    start = max(0, position - 20)
    end = min(len(text), position + length + 20)
    piece = "..." if start > 0 else ""
    piece += text[start:position] + "[" + text[position:position + length] + "]"
    piece += text[position + length:end]
    if end < len(text):
        piece += "..."
    return piece


def search_terms(text, terms_text) -> list:
    """Occurrences of the typed terms in the preview text (searchTerms):
    [{term, context}], at most 20 per term, terms shorter than 3
    characters ignored, case-insensitive. Empty list means "no matches"."""
    found = []
    if not text:
        return found
    lower = text.lower()
    for raw in terms_text.split("\n"):
        term = raw.strip()
        if len(term) < 3:
            continue
        wanted = term.lower()
        start = 0
        count = 0
        while count < 20:
            position = lower.find(wanted, start)
            if position < 0:
                break
            count += 1
            found.append({"term": term, "context": match_context(text, position, len(wanted))})
            start = position + len(wanted)
    return found


# ---------------------------------------------------------------------------
# Live streaming events (live.js)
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
# Block versions (blocks.js)
# ---------------------------------------------------------------------------

def version_label(version) -> Msg | str:
    """"v2 - message 3" (a Msg) or only "v2" without a message (versionLabel)."""
    if version.get("message"):
        return msg("block.versionMessage", n=version.get("n"), message=version["message"])
    return "v%s" % version.get("n")


def view_lines(version, view: str) -> list:
    """Lines to show in a block view (code, sent or changes):
    [{kind, text}]. In "changes" the +/- prefix goes in the text so color
    is not the only cue; a "skip" line keeps its server text in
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
    copied with its raw server text."""
    return "\n".join(line["text"] + line.get("server_text", "") for line in view_lines(version, view))


# ---------------------------------------------------------------------------
# Automatic title (title.js)
# ---------------------------------------------------------------------------

def auto_title_on(config) -> bool:
    """False when "Name new chats automatically" is off: the server then
    asks for no title, so there is nothing to wait for (autoTitleOn)."""
    return not config or config.get("auto_title") is not False
