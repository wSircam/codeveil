"""Serialization for the page: JSON views of the configuration, the
chats, the reports and the results of sending, collecting and previewing.

The AI answers and the requests are restored with restore_prose when
served; on disk they stay obfuscated. The chat list never includes code
or code names.

The JSON keys and the role/meta values are the HTTP and on-disk wire
format shared with the page; they keep their current names.
"""

from __future__ import annotations

import difflib

from . import languages
from .carpeta import new_names_pending
from .chats import ChatError
from .config import find_model, model_for_page, model_reasoning
from .respuesta import nuevos_en_respuestas, pedidos, restaurar
from .restore import restore_code, restore_prose
from .template import STARTER_MESSAGE


def config_view(config: dict) -> dict:
    """Configuration visible to the page. The internal keys are in
    English; the page API keeps its current names."""
    config = config or {}
    return {
        "workspace_root": str(config.get("workspace_root") or ""),
        "equipos": list(config.get("teams") or []),
        "default_mode": str(config.get("default_mode") or "carpeta"),
        "cli_instructions_filename": config.get("cli_instructions_filename"),
        "proveedores": _providers_view(config.get("providers")),
        "modelo_por_defecto": _default_view(config.get("default_model")),
    }


def _default_view(value):
    """Internal default_model (English) -> {proveedor, modelo} of the page."""
    if not isinstance(value, dict):
        return None
    return {"proveedor": value.get("provider"), "modelo": value.get("model")}


def _providers_view(providers) -> list:
    """Providers for the selector: only name, type and models.

    Nothing else goes to the page (neither baseURL nor extra fields that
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
            "nombre": str(item.get("name") or ""),
            "tipo": str(item.get("type") or "openai"),
            "modelos": models,
        })
    return result


def _meta_summary(meta: dict) -> str:
    """Summary of what was sent: 2 new, 1 updated, 1 unchanged."""
    meta = meta or {}
    return "%d nuevos, %d actualizados, %d sin cambios" % (
        len(meta.get("nuevos") or []),
        len(meta.get("actualizados") or []),
        len(meta.get("sin_cambios") or []),
    )


def _turn_tokens(turn, key="tokens"):
    """{"entrada", "salida"} stored in the turn (meta[key]: "tokens" in
    the answer, "tokens_resumen" in a rebuild message with a summary), or
    None if it is not valid."""
    tokens = (turn.meta or {}).get(key)
    if not isinstance(tokens, dict):
        return None
    counts = []
    for field in ("entrada", "salida"):
        count = tokens.get(field)
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            return None
        counts.append(count)
    return {"entrada": counts[0], "salida": counts[1]}


def chat_tokens(chat):
    """Total tokens of the chat: sum of the answers with data and of the
    summary calls of "Rebuild context" (meta.tokens_resumen of the rebuild
    message that has meta.resumen) and of the automatic title
    (meta.tokens_titulo of the first message, only if the provider gave it).

    None if no call has it (never a false 0). "parcial" is True if some
    call has no data.
    """
    input_tokens = output_tokens = with_data = without_data = 0
    for turn in chat.turns:
        if turn.role == "mensaje" and "tokens_titulo" in (turn.meta or {}):
            # Automatic title (titulo.py): only stored if there was data.
            title = _turn_tokens(turn, "tokens_titulo")
            if title is not None:
                with_data += 1
                input_tokens += title["entrada"]
                output_tokens += title["salida"]
        if turn.role == "respuesta":
            tokens = _turn_tokens(turn)
        elif turn.role == "mensaje" and (turn.meta or {}).get("resumen"):
            tokens = _turn_tokens(turn, "tokens_resumen")
        else:
            continue
        if tokens is None:
            without_data += 1
            continue
        with_data += 1
        input_tokens += tokens["entrada"]
        output_tokens += tokens["salida"]
    if not with_data:
        return None
    return {"entrada": input_tokens, "salida": output_tokens, "parcial": without_data > 0}


def _context_summary(chat, turn, view) -> None:
    """Summary used in a "Rebuild context" with a summary, restored with
    the map like an answer (respuesta.restaurar: text and segments, never
    aliases). It goes in "resumen_contexto" because "resumen" is already
    the summary of what was sent (2 new, ...)."""
    meta = turn.meta or {}
    text = meta.get("resumen")
    if not meta.get("rebuild") or not isinstance(text, str) or not text.strip():
        return
    restored = restaurar(text, chat.mapping)
    view["resumen_contexto"] = restored["text"]
    view["resumen_segmentos"] = restored["segmentos"]
    tokens = _turn_tokens(turn, "tokens_resumen")
    if tokens:
        view["tokens_resumen"] = tokens


def reasoning_hidden(config, meta) -> bool:
    """True if the turn model has "Reasoning: show" set to no.

    The reasoning is stored anyway (meta.razonamiento): changing the
    setting to final or live shows it again in old turns. A model that is
    no longer in the config is shown (default final)."""
    if not config:
        return False
    meta = meta or {}
    model = find_model(config, str(meta.get("proveedor") or ""), str(meta.get("modelo") or ""))
    return model is not None and model_reasoning(model)[0] == "hidden"


def _turn_view(chat, turn, config=None) -> dict:
    """A turn for the page: real message or restored answer.

    In api mode the answer is split into text segments and code blocks,
    each one restored (respuesta.py), with the restoration warnings
    (unknown aliases, compound names, warnings).
    """
    view = {"n": turn.n, "role": turn.role, "text": "", "resumen": ""}
    if turn.role == "mensaje":
        view["text"] = turn.text
        view["resumen"] = _meta_summary(turn.meta)
        view["rebuild"] = bool((turn.meta or {}).get("rebuild"))
        _context_summary(chat, turn, view)
    elif chat.mode == "api":
        restored = restaurar(turn.text or "", chat.mapping)
        view["text"] = restored["text"]
        view["segmentos"] = restored["segmentos"]
        view["avisos"] = restored["avisos"]
        view["modelo"] = str((turn.meta or {}).get("modelo") or "")
        tokens = _turn_tokens(turn)
        if tokens:
            view["tokens"] = tokens
        reasoning = (turn.meta or {}).get("razonamiento")
        if isinstance(reasoning, str) and reasoning.strip() and not reasoning_hidden(config, turn.meta):
            view["razonamiento"] = restore_prose(reasoning, chat.mapping).text
    else:
        view["text"] = restore_prose(turn.text or "", chat.mapping).text
    return view


def _new_pending(chat) -> dict:
    """Pending NEW_ names: those of the blocks and, in api, those of the
    answers (only files, or "mentioned in answer N"). Those named with
    their real name (bautizo.py) are no longer pending."""
    pending = new_names_pending(chat)
    if chat.mode == "api":
        pending = nuevos_en_respuestas(chat, pending)
    named = chat.mapping.assigned_new_names()
    return {name: places for name, places in pending.items()
            if name not in named}


def chat_view(chat, config=None) -> dict:
    """ChatView: real texts and restored answers. With config, omits the
    reasoning of the models with "show: no"."""
    turns = [_turn_view(chat, turn, config) for turn in chat.turns]
    blocks = []
    for record in chat.blocks:
        last = record.last_version()
        blocks.append(
            {
                "block_id": record.block_id,
                "filename_real": record.filename_real,
                "label": record.label,
                "version": last.n if last else 0,
                "versiones": len(record.versions),
                "deleted": bool(record.deleted),
            }
        )
    return {
        "id": chat.id,
        "title": chat.title,
        "title_auto": bool(chat.title_auto),
        "mode": chat.mode,
        "perfil": chat.perfil,
        "status": chat.status,
        "archived_at": chat.archived_at,
        "goal": chat.goal,
        "terms": list(chat.terms),
        "workspace_path": chat.workspace_path,
        "starter_message": STARTER_MESSAGE if chat.mode == "carpeta" else "",
        "blocks": blocks,
        "turns": turns,
        "tokens": chat_tokens(chat),
        "ultima_revision": _last_review(chat),
        "pending_requests": _requests(chat, turns),
        "new_pending": _new_pending(chat),
        "new_named": chat.mapping.assigned_new_names(),
    }


def _last_review(chat):
    """Review report of the last sent message that stored it (meta.revision,
    api.py); None if the chat has no submissions with data."""
    for turn in reversed(chat.turns):
        if turn.role == "mensaje":
            review = (turn.meta or {}).get("revision")
            if isinstance(review, dict):
                return review
    return None


def _requests(chat, turns: list) -> list:
    """Requests from the AI: in api, the questions of the LAST answer
    (respuesta.pedidos); in folder mode (legacy), the stored ones restored."""
    if chat.mode == "api":
        for view in reversed(turns):
            if view["role"] == "respuesta":
                return pedidos(view.get("segmentos") or [])
        return []
    return [restore_prose(request, chat.mapping).text for request in chat.pending_requests]


def _message_number(chat, turn_number: int) -> int:
    """Human message number (1, 2, ...) of the given turn; 0 if it is not
    found (old versions without a turn)."""
    number = 0
    for turn in chat.turns:
        if turn.role == "mensaje":
            number += 1
            if turn.n == turn_number:
                return number
    return 0


def _changes(previous: str, current: str, context: int = 3) -> list:
    """Simple line diff (difflib) for the page: [{tipo, text}] with tipo
    igual | mas | menos | salto ("N lineas iguales")."""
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
                changes.extend({"tipo": "igual", "text": t} for t in first)
                changes.append({"tipo": "salto", "text": "%d lineas iguales" % skipped})
                changes.extend({"tipo": "igual", "text": t} for t in last)
            else:
                changes.extend({"tipo": "igual", "text": t} for t in equal)
            continue
        changes.extend({"tipo": "menos", "text": t} for t in old_lines[i1:i2])
        changes.extend({"tipo": "mas", "text": t} for t in new_lines[j1:j2])
    return changes


def block_view(chat, block_id: str) -> dict:
    """Versions of a chat fragment: each with its restored code (real
    names), what was sent (obfuscated) and the line diff against the
    previous stored version. Requested on demand
    (GET /api/chats/<id>/bloques/<block_id>) so as not to restore all the
    versions in every chat_view."""
    record = None
    for candidate in chat.blocks:
        if candidate.block_id == block_id:
            record = candidate
    if record is None:
        raise ChatError("fragmento no encontrado")
    language = languages.for_file(record.filename_real)
    versions = []
    previous = None
    for version in record.versions:
        code = restore_code(version.obf_text or "", chat.mapping, language).text
        versions.append({
            "n": version.n,
            "turno": version.turn,
            "mensaje": _message_number(chat, version.turn),
            "code": code,
            "enviado": version.obf_text or "",
            "cambios": _changes(previous, code) if previous is not None else None,
        })
        previous = code
    return {
        "block_id": record.block_id,
        "filename_real": record.filename_real,
        "label": record.label,
        "deleted": bool(record.deleted),
        "versiones": versions,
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


def send_result_view(result) -> dict:
    """Serialized SendResult."""
    return {
        "ok": bool(result.ok),
        "report": report_view(result.report),
        "written": list(result.written),
        "unchanged": list(result.unchanged),
        "conflicts": [dict(c) for c in result.conflicts],
        "starter_message": result.starter_message,
        "error": result.error,
    }


def collect_view(result) -> dict:
    """Serialized CollectResult."""
    return {
        "files": [
            {
                "status": change.status,
                "block_id": change.block_id,
                "name_real": change.name_real,
                "name_alias": change.name_alias,
                "diff": change.diff,
                "after_real": change.after_real,
            }
            for change in result.files
        ],
        "notes": result.notes,
        "requests": list(result.requests),
        "new_names": dict(result.new_names or {}),
        "unknown_aliases": list(result.unknown_aliases),
        "suspicious": [dict(item) for item in result.suspicious],
        "warnings": list(result.warnings),
    }


def preview_view(result) -> dict:
    """Result of previewing: the final text, the report and the
    conflicts, with no effects on the chat."""
    return {
        "ok": bool(result.ok),
        "markdown": result.prompt_md,
        "report": report_view(result.report),
        "conflicts": [dict(c) for c in result.conflicts],
        "error": result.error,
        "bloquea": bool(result.bloquea),
    }


def api_preview_view(result) -> dict:
    """Api mode preview: the exact text of the messages."""
    return {
        "ok": bool(result.ok),
        "markdown": result.texto,
        "sistema": result.sistema,
        "mensajes": [dict(m) for m in result.mensajes],
        "report": report_view(result.report),
        "conflicts": [],
        "error": result.error,
        "bloquea": bool(result.bloquea),
    }


def api_result_view(result) -> dict:
    """Result of sending or rebuilding in api mode (without the API key)."""
    return {
        "ok": bool(result.ok),
        "report": report_view(result.report),
        "written": [],
        "unchanged": [],
        "conflicts": [],
        "starter_message": "",
        "error": result.error,
        "proveedor": result.proveedor,
        "modelo": result.modelo,
        "respuesta": result.respuesta,
        "tokens": result.tokens,
        "tokens_resumen": result.tokens_resumen,
    }
