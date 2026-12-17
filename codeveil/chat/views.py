"""Serialization for the UI: JSON views of the configuration, the
chats, the reports and the results of sending and previewing.

The AI answers are restored with restore_prose when
served; on disk they stay obfuscated. The chat list never includes code
or code names.

The JSON keys and the role/meta values are the service and on-disk
format shared with the UI. Error fields ("error") are the error
objects of errors.py ({code, message, params}) or null.
"""

from __future__ import annotations

import difflib
import re

from .. import languages
from ..core.symbols import KIND_CLS, KIND_CONST, KIND_FN, KIND_PROP, PRIORITY_CALL, merge_symbols
from .chats import ChatError
from ..configuration.config import auto_title_enabled, find_model, model_for_page, model_reasoning
from ..errors import ErrorCode
from .response import BlockContext, new_in_responses, restore_response
from ..core.restore import restore_code, restore_prose
from .turns import new_names_pending


def config_view(config: dict) -> dict:
    """Configuration visible to the UI."""
    config = config or {}
    return {
        "teams": list(config.get("teams") or []),
        "providers": _providers_view(config.get("providers")),
        "default_model": _default_view(config.get("default_model")),
        "auto_title": auto_title_enabled(config),
    }


def _default_view(value):
    """default_model -> {provider, model} for the UI."""
    if not isinstance(value, dict):
        return None
    return {"provider": value.get("provider"), "model": value.get("model")}


def _providers_view(providers) -> list:
    """Providers for the selector: only name, type and models.

    Nothing else goes to the UI (neither baseURL nor extra fields that
    someone put by mistake, such as a key).
    """
    result = []
    for item in providers or []:
        if not isinstance(item, dict):
            continue
        models = []
        for model in item.get("models") or []:
            if model:
                models.append(model_for_page(model))
        result.append({
            "name": str(item.get("name") or ""),
            "type": str(item.get("type") or "openai"),
            "models": models,
        })
    return result


def _meta_summary(meta: dict) -> str:
    """Summary of what was sent: 2 new, 1 updated, 1 unchanged."""
    meta = meta or {}
    return "%d new, %d updated, %d unchanged" % (
        len(meta.get("new") or []),
        len(meta.get("updated") or []),
        len(meta.get("unchanged") or []),
    )


def _turn_tokens(turn, key="tokens"):
    """{"input", "output"} stored in the turn (meta[key]: "tokens" in
    the response), or None if it is not valid."""
    tokens = (turn.meta or {}).get(key)
    if not isinstance(tokens, dict):
        return None
    counts = []
    for field in ("input", "output"):
        count = tokens.get(field)
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            return None
        counts.append(count)
    return {"input": counts[0], "output": counts[1]}


def _turn_timing(turn):
    """{"total_ms", "first_ms"} stored in a response turn, or None if it
    is missing or not valid (first_ms may be None: a full call)."""
    timing = (turn.meta or {}).get("timing")
    if not isinstance(timing, dict):
        return None

    def valid(value):
        return not isinstance(value, bool) and isinstance(value, int) and value >= 0

    total = timing.get("total_ms")
    first = timing.get("first_ms")
    if not valid(total) or not (first is None or valid(first)):
        return None
    return {"total_ms": total, "first_ms": first}


def chat_tokens(chat):
    """Total tokens of the chat: sum of the responses with data and of the
    automatic title (meta.tokens_title of the first message, only if the
    provider gave it).

    None if no call has it (never a false 0). "partial" is True if some
    call has no data.
    """
    input_tokens = output_tokens = with_data = without_data = 0
    for turn in chat.turns:
        if turn.role == "message" and "tokens_title" in (turn.meta or {}):
            # Automatic title (auto_title.py): only stored if there was data.
            title = _turn_tokens(turn, "tokens_title")
            if title is not None:
                with_data += 1
                input_tokens += title["input"]
                output_tokens += title["output"]
        if turn.role == "response":
            tokens = _turn_tokens(turn)
        else:
            continue
        if tokens is None:
            without_data += 1
            continue
        with_data += 1
        input_tokens += tokens["input"]
        output_tokens += tokens["output"]
    if not with_data:
        return None
    return {"input": input_tokens, "output": output_tokens, "partial": without_data > 0}


def reasoning_hidden(config, meta) -> bool:
    """True if the turn model has "Reasoning: display" set to hidden.

    The reasoning is stored anyway (meta.reasoning): changing the
    setting to final or live shows it again in old turns. A model that is
    no longer in the config is shown (default final)."""
    if not config:
        return False
    meta = meta or {}
    model = find_model(config, str(meta.get("provider") or ""), str(meta.get("model") or ""))
    return model is not None and model_reasoning(model)[0] == "hidden"


def _turn_view(chat, turn, config=None) -> dict:
    """A turn for the UI: real message or restored response.

    The response is split into text segments and code blocks, each one
    restored (response.py), with the restoration warnings (unknown
    aliases, compound names, warnings). Each code segment carries its
    language, variant, where the language came from (source) and whether
    the variant was auto-detected (response.block_language), honoring the
    user's per-block choices stored in the turn.
    """
    view = {"n": turn.n, "role": turn.role, "text": "", "summary": ""}
    if turn.role == "message":
        view["text"] = turn.text
        view["summary"] = _meta_summary(turn.meta)
        pr_review = (turn.meta or {}).get("pr_review")
        if isinstance(pr_review, dict):
            # The chat shows what the user wrote, not the review request.
            view["text"] = str(pr_review.get("note") or "")
            view["pr_review"] = True
            if pr_review.get("link"):
                view["pr_link"] = str(pr_review["link"])
    else:
        restored = restore_response(turn.text or "", chat.mapping,
                                    BlockContext.for_chat(chat, turn))
        view["text"] = restored["text"]
        view["segments"] = restored["segments"]
        view["warnings"] = restored["warnings"]
        view["model"] = str((turn.meta or {}).get("model") or "")
        tokens = _turn_tokens(turn)
        if tokens:
            view["tokens"] = tokens
        timing = _turn_timing(turn)
        if timing:
            view["timing"] = timing
        reasoning = (turn.meta or {}).get("reasoning")
        if isinstance(reasoning, str) and reasoning.strip() and not reasoning_hidden(config, turn.meta):
            view["reasoning"] = restore_prose(reasoning, chat.mapping).text
    return view


def _new_pending(chat) -> dict:
    """Pending NEW_ names: those of the blocks and those of the responses
    (only files, or "mentioned in response N"). Those named with their real name (naming.py) are no
    longer pending."""
    pending = new_names_pending(chat)
    pending = new_in_responses(chat, pending)
    named = chat.mapping.assigned_new_names()
    return {name: places for name, places in pending.items()
            if name not in named}


# Symbol kinds of the languages -> kind of a NEW_ name shown in the UI.
_NEW_KINDS = {KIND_CLS: "class", KIND_FN: "function", KIND_PROP: "property", KIND_CONST: "property"}


def _code_symbols(language, code: str) -> dict:
    """name -> (priority, kind) of one piece of code; {} if it cannot be read."""
    if language is None or not code:
        return {}
    try:
        return language.scan_symbols(language.tokenize(code)) or {}
    except Exception:
        return {}


# A NEW_ name right after a declaration keyword (Kotlin, Java, Swift,
# Groovy): "fun NEW_x", "fun Type.NEW_x", "val NEW_x", "class NEW_X"...
_NEW_DECLARATION_RE = re.compile(
    r"\b(class|interface|object|typealias|struct|enum|protocol|fun|func|def|val|var|let)"
    r"\s+(?:<[^>\n]*>\s*)?(?:[A-Za-z_][\w.]*\.)?(NEW_\w+)")
_DECLARATION_KINDS = {"class": "class", "interface": "class", "object": "class",
                      "typealias": "class", "struct": "class", "enum": "class",
                      "protocol": "class", "fun": "function", "func": "function",
                      "def": "function", "val": "property", "var": "property",
                      "let": "property"}
_CONSTANT_SHAPE_RE = re.compile(r"^NEW_[A-Z][A-Z0-9_]+$")


def _new_kinds(chat, names, turn_views) -> dict:
    """Kind of each pending NEW_ name: "class", "function" or "property".

    Read from the obfuscated last version of the blocks and from the code
    segments of the responses. In order: a declaration keyword right before
    the name decides (fun, val, class...); then a CONSTANT_SHAPE name is a
    property; then each language's own symbol rules, for names only seen
    used (a call or a member read). Names whose kind is not clear are left
    out. The symbol rules tell a call of a class from a call of a function
    by the first letter, which for a NEW_ name is always the N of the
    prefix: for those the letter after NEW_ decides, and a lowercase one is
    a function when it is called and a property when a member is read.
    """
    if not names:
        return {}
    symbols = {}
    codes = []
    for record in chat.blocks:
        if record.deleted or not record.versions:
            continue
        text = record.versions[-1].obf_text or ""
        codes.append(text)
        language = languages.by_filename(record.filename_real or "")
        symbols = merge_symbols(symbols, _code_symbols(language, text))
    for view in turn_views:
        for segment in view.get("segments") or []:
            if segment.get("type") != "code":
                continue
            code = segment.get("code") or ""
            codes.append(code)
            if segment.get("language"):
                language = languages.by_id(segment["language"])
                symbols = merge_symbols(symbols, _code_symbols(language, code))
    declared = {}
    for code in codes:
        for match in _NEW_DECLARATION_RE.finditer(code):
            declared.setdefault(match.group(2), _DECLARATION_KINDS[match.group(1)])
    kinds = {}
    for name in names:
        if name in declared:
            kinds[name] = declared[name]
            continue
        if _CONSTANT_SHAPE_RE.match(name):
            kinds[name] = "property"
            continue
        entry = symbols.get(name)
        if not entry or entry[0] < PRIORITY_CALL or entry[1] not in _NEW_KINDS:
            continue
        kind = _NEW_KINDS[entry[1]]
        if entry[0] == PRIORITY_CALL:
            kind = _called_new_kind(name, codes)
        if kind:
            kinds[name] = kind
    return kinds


def _called_new_kind(name: str, codes) -> str:
    """Kind of a NEW_ name only seen called or with a member read ("" if
    unclear)."""
    if name[4:5].isupper():
        return "class"
    pattern = re.escape(name)
    if any(re.search(r"\b%s\s*\(" % pattern, code) for code in codes):
        return "function"
    if any(re.search(r"\b%s\s*\." % pattern, code) for code in codes):
        return "property"
    return ""


def chat_view(chat, config=None) -> dict:
    """ChatView: real texts and restored responses. With config, omits the
    reasoning of the models with "display: hidden"."""
    turns = [_turn_view(chat, turn, config) for turn in chat.turns]
    pending = _new_pending(chat)
    blocks = []
    for record in chat.blocks:
        last = record.last_version()
        blocks.append(
            {
                "block_id": record.block_id,
                "filename_real": record.filename_real,
                "label": record.label,
                "version": last.n if last else 0,
                "version_count": len(record.versions),
                "deleted": bool(record.deleted),
                "source": record.source,
            }
        )
    return {
        "id": chat.id,
        "title": chat.title,
        "title_auto": bool(chat.title_auto),
        "status": chat.status,
        "archived_at": chat.archived_at,
        # Reasoning level chosen for the chat; None: the model's default.
        "reasoning_effort": chat.reasoning_effort,
        "goal": chat.goal,
        "terms": list(chat.terms),
        "blocks": blocks,
        "turns": turns,
        "tokens": chat_tokens(chat),
        "last_review": _last_review(chat),
        "new_pending": pending,
        "new_kinds": _new_kinds(chat, pending, turns),
        "new_named": chat.mapping.assigned_new_names(),
        "discarded_tokens": dict(chat.discarded_tokens) if chat.discarded_tokens else None,
        "names": code_names(chat.mapping),
        # Library packs: imported by the sends, turned on and off by hand
        # (packs.py), and the pack names the code of the chat also uses.
        "library_packs": list(chat.library_packs),
        "packs_on": list(chat.packs_on),
        "packs_off": list(chat.packs_off),
        "library_conflicts": library_conflicts(chat),
    }


def library_conflicts(chat) -> dict:
    """{pack id: names} of the packs that share a name with the code of the
    chat: the real names in its map (obfuscated, so the user's) plus the
    names its blocks declare while a pack kept them readable."""
    from . import packs
    from .turns import Fragment

    names = {name for name, entry in chat.mapping.symbols.items() if entry.get("kind") != "pkg"}
    fragments = []
    for record in chat.blocks:
        last = record.last_version()
        if last is not None and not record.deleted:
            fragments.append(Fragment(record.filename_real, last.obf_text))
    names |= packs.declared_names(fragments)
    return packs.conflicts(names & packs.pack_names())


def code_names(mapping) -> list:
    """Real code names of the chat map (classes, functions, properties,
    constants; no packages), most recent first: the message box suggests
    them (ui_logic.autocomplete). Local only, never sent."""
    names = [name for name, entry in mapping.symbols.items()
             if entry.get("kind") != "pkg" and not name.startswith("NEW_")]
    return list(reversed(names))


def _last_review(chat):
    """Review report of the last sent message that stored it (meta.review,
    api.py); None if the chat has no submissions with data."""
    for turn in reversed(chat.turns):
        if turn.role == "message":
            review = (turn.meta or {}).get("review")
            if isinstance(review, dict):
                return review
    return None


def _message_number(chat, turn_number: int) -> int:
    """Human message number (1, 2, ...) of the given turn; 0 if it is not
    found (old versions without a turn)."""
    number = 0
    for turn in chat.turns:
        if turn.role == "message":
            number += 1
            if turn.n == turn_number:
                return number
    return 0


def _changes(previous: str, current: str, context: int = 3) -> list:
    """Simple line diff (difflib) for the UI: [{type, text}] with type
    same | added | removed | skip ("N unchanged lines")."""
    old_lines = previous.split("\n")
    new_lines = current.split("\n")
    changes = []
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            equal = old_lines[i1:i2]
            if len(equal) > 2 * context + 1:
                first = equal[:context] if changes else []
                last = equal[-context:] if i2 < len(old_lines) else []
                skipped = len(equal) - len(first) - len(last)
                changes.extend({"type": "same", "text": t} for t in first)
                changes.append({"type": "skip", "text": "%d unchanged lines" % skipped})
                changes.extend({"type": "same", "text": t} for t in last)
            else:
                changes.extend({"type": "same", "text": t} for t in equal)
            continue
        changes.extend({"type": "removed", "text": t} for t in old_lines[i1:i2])
        changes.extend({"type": "added", "text": t} for t in new_lines[j1:j2])
    return changes


def block_view(chat, block_id: str) -> dict:
    """Versions of a chat fragment: each with its restored code (real
    names), what was sent (obfuscated) and the line diff against the
    previous stored version. Requested on demand
    (service.block) so as not to restore all the
    versions in every chat_view."""
    record = None
    for candidate in chat.blocks:
        if candidate.block_id == block_id:
            record = candidate
    if record is None:
        raise ChatError(ErrorCode.BLOCK_NOT_FOUND, "fragment not found")
    language = languages.for_file(record.filename_real)
    versions = []
    previous = None
    for version in record.versions:
        code = restore_code(version.obf_text or "", chat.mapping, language).text
        versions.append({
            "n": version.n,
            "turn": version.turn,
            "message": _message_number(chat, version.turn),
            "code": code,
            "sent": version.obf_text or "",
            "changes": _changes(previous, code) if previous is not None else None,
        })
        previous = code
    return {
        "block_id": record.block_id,
        "filename_real": record.filename_real,
        "label": record.label,
        # Local only (the compare window of a sent pull request file).
        "alias": record.file_alias or "",
        "language": language.id if language else "",
        "deleted": bool(record.deleted),
        "versions": versions,
    }


def report_view(report) -> dict:
    """Review report (right panel)."""
    kept = {}
    for category in sorted(report.kept or {}):
        kept[category] = list(report.kept[category])
    return {
        "kept": kept,
        "strings_total": report.strings_total,
        "strings_interpolated": report.strings_interpolated,
        "new_in_prompt": list(report.new_in_prompt),
        "plain_words_matching": list(report.plain_words_matching),
        "declared_but_kept": list(report.declared_but_kept),
        "errors": list(report.errors),
        "warnings": list(report.warnings),
        "counts": dict(report.counts or {}),
    }


def api_preview_view(result) -> dict:
    """Preview: the exact text of the messages."""
    return {
        "ok": bool(result.ok),
        "markdown": result.text,
        "system": result.system,
        "messages": [dict(m) for m in result.messages],
        "report": report_view(result.report),
        # Fingerprints of the leaks found (report.finding_id): a forced
        # send covers only these (reviewed_findings). Not stored anywhere.
        "findings": list(getattr(result.report, "findings", None) or []),
        # The same leaks with their raw value ({kind, value}) so the
        # preview can point at them. Local only, never stored.
        "leaks": [dict(item) for item in getattr(result.report, "leaks", None) or []],
        "error": result.error,
        "blocking": bool(result.blocking),
        # The new message in parts (api.message_layout): the preview shows
        # the user's text, the pull request request and each file apart.
        "layout": [dict(part) for part in result.layout or []],
    }


def api_result_view(result) -> dict:
    """Result of sending (without the API key)."""
    return {
        "ok": bool(result.ok),
        "report": report_view(result.report),
        "error": result.error,
        "provider": result.provider,
        "model": result.model,
        "response": result.response,
        "tokens": result.tokens,
    }
