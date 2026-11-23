"""Serializacion para la pagina (06, seccion 3): vistas JSON de la
configuracion, los chats, los reportes y los resultados de enviar,
recoger y previsualizar.

Las respuestas de la IA y los pedidos se restauran con restore_prose al
servirlos; en el disco quedan ofuscados. El listado de chats nunca
incluye codigo ni nombres de codigo.
"""

from __future__ import annotations

import difflib

from . import lenguajes
from .carpeta import new_names_pending
from .chats import ChatError
from .config import find_model, model_for_page, model_reasoning
from .respuesta import nuevos_en_respuestas, pedidos, restaurar
from .restore import restore_code, restore_prose
from .template import STARTER_MESSAGE


def config_view(config: dict) -> dict:
    """Configuracion visible para la pagina (06, seccion 3). Las claves
    internas son en ingles; la API de la pagina conserva el espanol."""
    config = config or {}
    return {
        "workspace_root": str(config.get("workspace_root") or ""),
        "equipos": list(config.get("teams") or []),
        "default_mode": str(config.get("default_mode") or "carpeta"),
        "cli_instructions_filename": config.get("cli_instructions_filename"),
        "proveedores": _proveedores_view(config.get("providers")),
        "modelo_por_defecto": _defecto_view(config.get("default_model")),
    }


def _defecto_view(valor):
    """default_model interno (ingles) -> {proveedor, modelo} de la pagina."""
    if not isinstance(valor, dict):
        return None
    return {"proveedor": valor.get("provider"), "modelo": valor.get("model")}


def _proveedores_view(proveedores) -> list:
    """Proveedores para el selector: solo nombre, tipo y modelos.

    Nada mas sale hacia la pagina (ni baseURL ni campos de mas que
    alguien haya puesto por error, como una key).
    """
    lista = []
    for item in proveedores or []:
        if not isinstance(item, dict):
            continue
        modelos = []
        for modelo in item.get("models") or []:
            if modelo:
                modelos.append(model_for_page(modelo))
        lista.append({
            "nombre": str(item.get("name") or ""),
            "tipo": str(item.get("type") or "openai"),
            "modelos": modelos,
        })
    return lista


def _resumen_meta(meta: dict) -> str:
    """Resumen de lo enviado: 2 nuevos, 1 actualizado, 1 sin cambios."""
    meta = meta or {}
    return "%d nuevos, %d actualizados, %d sin cambios" % (
        len(meta.get("nuevos") or []),
        len(meta.get("actualizados") or []),
        len(meta.get("sin_cambios") or []),
    )


def _tokens_turno(turn, clave="tokens"):
    """{"entrada", "salida"} guardado en el turno (meta[clave]: "tokens" en
    la respuesta, "tokens_resumen" en un mensaje de rebuild con resumen),
    o None si no es valido."""
    tokens = (turn.meta or {}).get(clave)
    if not isinstance(tokens, dict):
        return None
    valores = []
    for clave in ("entrada", "salida"):
        valor = tokens.get(clave)
        if isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:
            return None
        valores.append(valor)
    return {"entrada": valores[0], "salida": valores[1]}


def tokens_chat(chat):
    """Total de tokens del chat: suma de las respuestas con dato y de las
    llamadas de resumen de "Recrear contexto" (meta.tokens_resumen del
    mensaje de rebuild que tiene meta.resumen) y del titulo automatico
    (meta.tokens_titulo del primer mensaje, solo si el proveedor lo dio).

    None si ninguna llamada lo tiene (nunca un 0 falso). "parcial" es
    True si alguna llamada no tiene dato.
    """
    entrada = salida = con_dato = sin_dato = 0
    for turn in chat.turns:
        if turn.role == "mensaje" and "tokens_titulo" in (turn.meta or {}):
            # Titulo automatico (titulo.py): solo se guarda si hubo dato.
            titulo = _tokens_turno(turn, "tokens_titulo")
            if titulo is not None:
                con_dato += 1
                entrada += titulo["entrada"]
                salida += titulo["salida"]
        if turn.role == "respuesta":
            tokens = _tokens_turno(turn)
        elif turn.role == "mensaje" and (turn.meta or {}).get("resumen"):
            tokens = _tokens_turno(turn, "tokens_resumen")
        else:
            continue
        if tokens is None:
            sin_dato += 1
            continue
        con_dato += 1
        entrada += tokens["entrada"]
        salida += tokens["salida"]
    if not con_dato:
        return None
    return {"entrada": entrada, "salida": salida, "parcial": sin_dato > 0}


def _resumen_contexto(chat, turn, vista) -> None:
    """Resumen usado en un "Recrear contexto" con resumen, restaurado con
    el mapa como una respuesta (respuesta.restaurar: texto y segmentos,
    nunca alias). Va en "resumen_contexto" porque "resumen" ya es el
    resumen de lo enviado (2 nuevos, ...)."""
    meta = turn.meta or {}
    texto = meta.get("resumen")
    if not meta.get("rebuild") or not isinstance(texto, str) or not texto.strip():
        return
    restaurado = restaurar(texto, chat.mapping)
    vista["resumen_contexto"] = restaurado["text"]
    vista["resumen_segmentos"] = restaurado["segmentos"]
    tokens = _tokens_turno(turn, "tokens_resumen")
    if tokens:
        vista["tokens_resumen"] = tokens


def razonamiento_oculto(config, meta) -> bool:
    """True si el modelo del turno tiene "Razonamiento: mostrar" en no.

    El razonamiento se guarda igual (meta.razonamiento): cambiar el
    ajuste a final o vivo lo vuelve a mostrar en los turnos viejos. Un
    modelo que ya no esta en la config se muestra (por defecto final)."""
    if not config:
        return False
    meta = meta or {}
    modelo = find_model(config, str(meta.get("proveedor") or ""), str(meta.get("modelo") or ""))
    return modelo is not None and model_reasoning(modelo)[0] == "hidden"


def _turn_view(chat, turn, config=None) -> dict:
    """Un turno para la pagina: mensaje real o respuesta restaurada.

    En modo api la respuesta se parte en segmentos de texto y bloques
    de codigo, cada uno restaurado (respuesta.py), con los avisos de
    restauracion (alias desconocidos, nombres compuestos, warnings).
    """
    vista = {"n": turn.n, "role": turn.role, "text": "", "resumen": ""}
    if turn.role == "mensaje":
        vista["text"] = turn.text
        vista["resumen"] = _resumen_meta(turn.meta)
        vista["rebuild"] = bool((turn.meta or {}).get("rebuild"))
        _resumen_contexto(chat, turn, vista)
    elif chat.mode == "api":
        restaurada = restaurar(turn.text or "", chat.mapping)
        vista["text"] = restaurada["text"]
        vista["segmentos"] = restaurada["segmentos"]
        vista["avisos"] = restaurada["avisos"]
        vista["modelo"] = str((turn.meta or {}).get("modelo") or "")
        tokens = _tokens_turno(turn)
        if tokens:
            vista["tokens"] = tokens
        razon = (turn.meta or {}).get("razonamiento")
        if isinstance(razon, str) and razon.strip() and not razonamiento_oculto(config, turn.meta):
            vista["razonamiento"] = restore_prose(razon, chat.mapping).text
    else:
        vista["text"] = restore_prose(turn.text or "", chat.mapping).text
    return vista


def _new_pending(chat) -> dict:
    """NEW_ pendientes: los de los bloques y, en api, los de respuestas
    (solo archivos, o "mencionado en la respuesta N"). Los bautizados
    con su nombre real (bautizo.py) ya no estan pendientes."""
    pendientes = new_names_pending(chat)
    if chat.mode == "api":
        pendientes = nuevos_en_respuestas(chat, pendientes)
    bautizados = chat.mapping.bautizados()
    return {nombre: lugares for nombre, lugares in pendientes.items()
            if nombre not in bautizados}


def chat_view(chat, config=None) -> dict:
    """ChatView de 06: textos reales y respuestas restauradas. Con config,
    omite el razonamiento de los modelos con "mostrar: no"."""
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
        "tokens": tokens_chat(chat),
        "ultima_revision": _ultima_revision(chat),
        "pending_requests": _pedidos(chat, turns),
        "new_pending": _new_pending(chat),
        "new_named": chat.mapping.bautizados(),
    }


def _ultima_revision(chat):
    """Reporte de revision del ultimo mensaje enviado que lo guardo
    (meta.revision, api.py); None si el chat no tiene envios con dato."""
    for turn in reversed(chat.turns):
        if turn.role == "mensaje":
            revision = (turn.meta or {}).get("revision")
            if isinstance(revision, dict):
                return revision
    return None


def _pedidos(chat, turns: list) -> list:
    """Pedidos de la IA: en api, las preguntas de la ULTIMA respuesta
    (respuesta.pedidos); en carpeta (legado), los guardados restaurados."""
    if chat.mode == "api":
        for vista in reversed(turns):
            if vista["role"] == "respuesta":
                return pedidos(vista.get("segmentos") or [])
        return []
    return [restore_prose(pedido, chat.mapping).text for pedido in chat.pending_requests]


def _numero_mensaje(chat, turno: int) -> int:
    """Numero de mensaje del humano (1, 2, ...) del turno dado; 0 si no
    se encuentra (versiones viejas sin turno)."""
    numero = 0
    for turn in chat.turns:
        if turn.role == "mensaje":
            numero += 1
            if turn.n == turno:
                return numero
    return 0


def _cambios(anterior: str, actual: str, contexto: int = 3) -> list:
    """Diff de lineas simple (difflib) para la pagina: [{tipo, text}]
    con tipo igual | mas | menos | salto ("N lineas iguales")."""
    viejas = anterior.split("\n")
    nuevas = actual.split("\n")
    cambios = []
    matcher = difflib.SequenceMatcher(None, viejas, nuevas, autojunk=False)
    for etiqueta, i1, i2, j1, j2 in matcher.get_opcodes():
        if etiqueta == "equal":
            iguales = viejas[i1:i2]
            if len(iguales) > 2 * contexto + 1:
                primeras = iguales[:contexto] if cambios else []
                ultimas = iguales[-contexto:] if i2 < len(viejas) else []
                saltadas = len(iguales) - len(primeras) - len(ultimas)
                cambios.extend({"tipo": "igual", "text": t} for t in primeras)
                cambios.append({"tipo": "salto", "text": "%d lineas iguales" % saltadas})
                cambios.extend({"tipo": "igual", "text": t} for t in ultimas)
            else:
                cambios.extend({"tipo": "igual", "text": t} for t in iguales)
            continue
        cambios.extend({"tipo": "menos", "text": t} for t in viejas[i1:i2])
        cambios.extend({"tipo": "mas", "text": t} for t in nuevas[j1:j2])
    return cambios


def bloque_view(chat, block_id: str) -> dict:
    """Versiones de un fragmento del chat (06, seccion 4): cada una con
    su codigo restaurado (nombres reales), lo que se envio (ofuscado) y
    el diff de lineas contra la version anterior guardada. Se pide bajo
    demanda (GET /api/chats/<id>/bloques/<block_id>) para no restaurar
    todas las versiones en cada chat_view."""
    record = None
    for candidato in chat.blocks:
        if candidato.block_id == block_id:
            record = candidato
    if record is None:
        raise ChatError("fragmento no encontrado")
    lenguaje = lenguajes.para_archivo(record.filename_real)
    versiones = []
    anterior = None
    for version in record.versions:
        codigo = restore_code(version.obf_text or "", chat.mapping, lenguaje).text
        versiones.append({
            "n": version.n,
            "turno": version.turn,
            "mensaje": _numero_mensaje(chat, version.turn),
            "code": codigo,
            "enviado": version.obf_text or "",
            "cambios": _cambios(anterior, codigo) if anterior is not None else None,
        })
        anterior = codigo
    return {
        "block_id": record.block_id,
        "filename_real": record.filename_real,
        "label": record.label,
        "deleted": bool(record.deleted),
        "versiones": versiones,
    }


def report_view(report) -> dict:
    """Reporte de revision (06, seccion 4, panel derecho)."""
    kept = {}
    for categoria in sorted(report.kept or {}):
        kept[categoria] = list(report.kept[categoria])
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


def send_result_view(resultado) -> dict:
    """SendResult serializado (10, seccion 4)."""
    return {
        "ok": bool(resultado.ok),
        "report": report_view(resultado.report),
        "written": list(resultado.written),
        "unchanged": list(resultado.unchanged),
        "conflicts": [dict(c) for c in resultado.conflicts],
        "starter_message": resultado.starter_message,
        "error": resultado.error,
    }


def collect_view(resultado) -> dict:
    """CollectResult serializado (10, seccion 5)."""
    return {
        "files": [
            {
                "status": cambio.status,
                "block_id": cambio.block_id,
                "name_real": cambio.name_real,
                "name_alias": cambio.name_alias,
                "diff": cambio.diff,
                "after_real": cambio.after_real,
            }
            for cambio in resultado.files
        ],
        "notes": resultado.notes,
        "requests": list(resultado.requests),
        "new_names": dict(resultado.new_names or {}),
        "unknown_aliases": list(resultado.unknown_aliases),
        "suspicious": [dict(item) for item in resultado.suspicious],
        "warnings": list(resultado.warnings),
    }


def preview_view(resultado) -> dict:
    """Resultado de previsualizar (06, seccion 4): el texto final, el
    reporte y los conflictos, sin efectos en el chat."""
    return {
        "ok": bool(resultado.ok),
        "markdown": resultado.prompt_md,
        "report": report_view(resultado.report),
        "conflicts": [dict(c) for c in resultado.conflicts],
        "error": resultado.error,
        "bloquea": bool(resultado.bloquea),
    }


def api_preview_view(resultado) -> dict:
    """Vista previa del modo api: el texto exacto de los mensajes."""
    return {
        "ok": bool(resultado.ok),
        "markdown": resultado.texto,
        "sistema": resultado.sistema,
        "mensajes": [dict(m) for m in resultado.mensajes],
        "report": report_view(resultado.report),
        "conflicts": [],
        "error": resultado.error,
        "bloquea": bool(resultado.bloquea),
    }


def api_result_view(resultado) -> dict:
    """Resultado de enviar o reconstruir en modo api (sin la API key)."""
    return {
        "ok": bool(resultado.ok),
        "report": report_view(resultado.report),
        "written": [],
        "unchanged": [],
        "conflicts": [],
        "starter_message": "",
        "error": resultado.error,
        "proveedor": resultado.proveedor,
        "modelo": resultado.modelo,
        "respuesta": resultado.respuesta,
        "tokens": resultado.tokens,
        "tokens_resumen": resultado.tokens_resumen,
    }
