"""Modo carpeta (10, secciones 4 a 6): send_turn, collect_changes y
new_names_pending.

send_turn ofusca el mensaje y los fragmentos con el mapa del chat,
chequea la ida y vuelta, escanea fugas sobre todo lo que va a escribir
y recien entonces escribe los archivos en la carpeta de trabajo. Todo
el turno trabaja sobre una copia del chat; el chat real solo se
actualiza si todo salio bien. Ningun texto real, mapa ni JSON del chat
se escribe dentro de la carpeta de trabajo.

collect_changes recorre el primer nivel de la carpeta, clasifica los
archivos (modificado, nuevo, borrado, sin cambios, inesperado),
restaura RESPUESTA.md y agrega el turno de respuesta. Es idempotente:
una segunda recoleccion sin cambios no agrega versiones ni turnos.
"""

from __future__ import annotations

import copy
import difflib
import hashlib
import os
import re
from dataclasses import dataclass, field

from .chats import (
    ARCHIVED_MESSAGE,
    LEGACY_MARKER_NAME,
    MARKER_NAME,
    STATUS_ACTIVE,
    BlockRecord,
    ChatError,
    Turn,
    atomic_write_text,
    normalize_text,
    now_iso,
)
from . import lenguajes
from .lenguajes import perfiles
from .lexer import TOKEN_IDENT, tokenize
from .obfuscate import Block, InputDoc, obfuscate
from .report import (
    MSG_NAME,
    MSG_TERM,
    NEW_WORD_RE,
    check_roundtrip,
    network_findings,
)
from .restore import restore_code, restore_prose
from .template import STARTER_MESSAGE, load_folder_instructions, render_prompt_md
from .textproc import Options, Report, _shape_kind, transform_prose

CONTROL_FILES = ("INSTRUCCIONES.md", "PROMPT.md")
RESPONSE_FILENAME = "RESPUESTA.md"
RESERVED_LOWER = frozenset(
    ("prompt.md", "instrucciones.md", "respuesta.md", "prompt", "notes", "request")
)
MAX_FILE_BYTES = 1024 * 1024
WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
WORDS_RUN_RE = re.compile(r"\w+")
NOTES_RE = re.compile(r"^##\s*notas\s*$", re.IGNORECASE)
REQUESTS_RE = re.compile(r"^##\s*pedidos\s*$", re.IGNORECASE)
HEADER_RE = re.compile(r"^##\s")
BLOCK_ID_RE = re.compile(r"^b(\d+)$")


@dataclass
class Fragment:
    """Fragmento de codigo que envia el humano (10, seccion 4)."""

    filename: str
    code: str
    label: str = ""
    mode: str = "auto"


@dataclass
class SendResult:
    """Resultado de send_turn (10, seccion 4)."""

    ok: bool
    report: Report
    written: list
    unchanged: list
    conflicts: list
    starter_message: str
    error: str


@dataclass
class FileChange:
    """Cambio detectado en un archivo de la carpeta (10, seccion 5)."""

    status: str
    block_id: object
    name_real: str
    name_alias: str
    diff: str
    after_real: str


@dataclass
class CollectResult:
    """Resultado de collect_changes (10, seccion 5)."""

    files: list = field(default_factory=list)
    notes: str = ""
    requests: list = field(default_factory=list)
    new_names: dict = field(default_factory=dict)
    unknown_aliases: list = field(default_factory=list)
    suspicious: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


@dataclass
class PreviewResult:
    """Vista previa de un envio, sin efectos (06, seccion 4)."""

    ok: bool
    prompt_md: str
    report: Report
    nuevos: list
    actualizados: list
    sin_cambios: list
    conflicts: list
    error: str
    bloquea: bool = False


def _add_once(items: list, value) -> None:
    """Agrega value si no esta (orden de primera aparicion)."""
    if value not in items:
        items.append(value)


def _validate_name(value: str, kind: str, allow_empty: bool = False) -> str:
    """Valida un nombre de archivo o etiqueta (02, regla 15)."""
    name = (value or "").strip()
    if not name:
        if allow_empty:
            return ""
        raise ChatError("%s vacio" % kind)
    if any(ch in name for ch in ("/", "\\", "\x00")) or ".." in name:
        raise ChatError("%s con separadores o puntos suspensivos" % kind)
    if name.lower() in RESERVED_LOWER or name.startswith("."):
        raise ChatError("%s reservado" % kind)
    return name


def _validate_cli_filename(config: dict) -> None:
    """El nombre del archivo de instrucciones de la CLI debe ser simple."""
    name = (config or {}).get("cli_instructions_filename")
    if not name:
        return
    name = str(name)
    if (
        "/" in name
        or "\\" in name
        or ".." in name
        or name.startswith(".")
        or os.path.basename(name) != name
    ):
        raise ChatError("nombre de instrucciones de la CLI invalido")


def _split_filename(filename: str):
    """Parte Stem.ext; sin extension la ext es .kt (igual que 04 D.6)."""
    index = filename.rfind(".")
    if index <= 0:
        return filename, ".kt"
    return filename[:index], filename[index:]


def _file_alias(filename_real: str, mapping, allowlist) -> str:
    """Nombre alias base de un archivo real (10, seccion 4, paso 5)."""
    known = mapping.files.get(filename_real)
    if known:
        return known
    stem, ext = _split_filename(filename_real)
    if allowlist.keeps(stem):
        mapping.ensure_file(filename_real, filename_real)
        return filename_real
    alias = mapping.alias_of(stem)
    if alias is None:
        alias = mapping.ensure_symbol(stem, _shape_kind(stem))
    obfuscated = alias + ext
    mapping.ensure_file(filename_real, obfuscated)
    return obfuscated


def _with_suffix(base_alias: str, index: int) -> str:
    """Segundo bloque de un archivo: Cls1.kt -> Cls1__2.kt (10, paso 5)."""
    dot = base_alias.rfind(".")
    if dot <= 0:
        return "%s__%d" % (base_alias, index)
    return "%s__%d%s" % (base_alias[:dot], index, base_alias[dot:])


def _build_allowlist(chat, options: Options, fragments=()):
    """Allowlist del chat con sus terminos (igual que usa obfuscate).

    Activa los lenguajes de los bloques del chat y de los fragmentos
    nuevos (etapa 9), pero solo los del perfil del chat: un chat Android
    nunca conserva nombres por las listas de Swift ni al reves. No
    activa el perfil entero: un envio solo de Kotlin no suma las listas
    de XML (atributos y estilos), que dejarian sin ofuscar nombres como
    `title` o `destination` en el codigo. Sin ninguno queda Kotlin.
    """
    from .allowlist import Allowlist

    perfil = perfiles.de_chat(chat)
    nombres = [r.filename_real for r in chat.blocks if not r.deleted]
    nombres += [fragment.filename for fragment in fragments or ()]
    nombres = [nombre for nombre in nombres if perfil.acepta(nombre)]
    return Allowlist.load_default(
        terms=tuple(chat.terms),
        extra_keep=options.extra_keep,
        force_obfuscate=options.force_obfuscate,
        keep_short_names=options.keep_short_names,
        max_short_len=options.max_short_len,
        lenguajes_activos=lenguajes.ids_de_archivos(nombres),
    )


def _next_block_id(chat) -> str:
    """Siguiente id de bloque: b1, b2, ..."""
    top = 0
    for record in chat.blocks:
        match = BLOCK_ID_RE.match(record.block_id or "")
        if match:
            top = max(top, int(match.group(1)))
    return "b%d" % (top + 1)


def _message_number(chat) -> int:
    """Numero del siguiente mensaje del humano."""
    return sum(1 for turn in chat.turns if turn.role == "mensaje") + 1


def _version_turn(chat) -> int:
    """Numero secuencial para las versiones de bloque."""
    return len(chat.turns) + 1


def _read_if_exists(path: str):
    """Contenido de un archivo o None si no existe o falla la lectura."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return None


def _sha256(path: str) -> str:
    """Sha256 del contenido de un archivo."""
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def _accumulate(result: CollectResult, restore_result) -> None:
    """Junta los datos de un RestoreResult en el CollectResult."""
    for name, count in restore_result.new_names.items():
        result.new_names[name] = result.new_names.get(name, 0) + count
    for item in restore_result.unknown_aliases:
        _add_once(result.unknown_aliases, item)
    for item in restore_result.suspicious:
        if item not in result.suspicious:
            result.suspicious.append(item)
    for item in restore_result.warnings:
        _add_once(result.warnings, item)


def _accumulate_secondary(result: CollectResult, restore_result) -> None:
    """Como _accumulate, pero sin contar NEW_ (ya cuentan en despues)."""
    for item in restore_result.unknown_aliases:
        _add_once(result.unknown_aliases, item)
    for item in restore_result.suspicious:
        if item not in result.suspicious:
            result.suspicious.append(item)
    for item in restore_result.warnings:
        _add_once(result.warnings, item)


# ----------------------------------------------------------------------
# send_turn (10, seccion 4)
# ----------------------------------------------------------------------


def _validate_envio(chat, message: str, fragments: list) -> str:
    """Validaciones comunes de un envio (10, pasos 3 y 4); ChatError si no."""
    if chat.status != STATUS_ACTIVE:
        raise ChatError(ARCHIVED_MESSAGE)
    message = message or ""
    if not message.strip() and not fragments:
        raise ChatError("envio vacio: falta el mensaje y los fragmentos")
    perfil = perfiles.de_chat(chat)
    existing_keys = {
        (record.filename_real, record.label) for record in chat.blocks
        if not record.deleted
    }
    for fragment in fragments or []:
        _validate_name(fragment.filename, "nombre de archivo")
        if lenguajes.por_nombre_archivo(fragment.filename) is None:
            raise ChatError(lenguajes.mensaje_no_soportada(fragment.filename))
        if not perfil.acepta(fragment.filename):
            raise ChatError(perfil.mensaje_no_permitida(fragment.filename))
        _validate_name(fragment.label or "", "etiqueta", allow_empty=True)
        mode = fragment.mode or "auto"
        if mode not in ("auto", "update", "new"):
            raise ChatError("modo de fragmento invalido")
        key = (fragment.filename, fragment.label or "")
        if mode == "new" and key in existing_keys:
            raise ChatError("la etiqueta ya existe: usa otra etiqueta")
        if mode == "update" and key not in existing_keys:
            raise ChatError("el bloque a actualizar no existe")
    return message


def _compose_turn(
    work,
    message: str,
    fragments: list,
    options,
    allowlist,
    workspace_path: str,
    resolutions: dict,
) -> dict:
    """Pasos 5 a 8 del envio (10, seccion 4), sin escribir nada.

    Ofusca, chequea la ida y vuelta, planifica bloques, clasifica
    conflictos, reofusca objetivo e historial, arma PROMPT.md y escanea
    fugas. Muta work.mapping (es una copia del chat). El texto devuelto
    es exactamente el PROMPT.md que escribira send_turn.
    """
    doc = InputDoc(
        prompt=message,
        blocks=[Block(fragment.filename, fragment.code) for fragment in fragments],
        terms=list(work.terms),
    )
    result = obfuscate(doc, options, mapping=work.mapping, allowlist=allowlist)
    report = result.report

    # Paso 7: chequeo de ida y vuelta; no se puede forzar.
    for fragment, obf_block in zip(fragments, result.doc.blocks):
        failure = check_roundtrip(
            fragment.code, obf_block.code, work.mapping,
            lenguajes.para_archivo(fragment.filename),
        )
        if failure is not None:
            raise ChatError(failure)

    # Pasos 4 y 5: plan por fragmento con su nombre alias.
    plans = _plan_blocks(work, fragments, result.doc.blocks, allowlist)

    # Paso 9: conflictos y clasificacion (nuevos, actualizados, sin cambios).
    nuevos, actualizados, unchanged, conflicts = _resolve_plans(
        work, plans, workspace_path, resolutions
    )
    plan_aliases = {plan["file_alias"] for plan in plans}
    sin_cambios = sorted(
        set(unchanged)
        | set(
            record.file_alias
            for record in work.blocks
            if not record.deleted and record.file_alias not in plan_aliases
        )
    )

    # Paso 6: objetivo, historial y pedidos con el mapa ya actualizado.
    prose_report = Report()
    goal_obf = transform_prose(
        work.goal or "", work.mapping, allowlist, options, prose_report
    )
    history = []
    message_count = 0
    for turn in work.turns:
        if turn.role != "mensaje":
            continue
        message_count += 1
        history.append(
            (message_count, transform_prose(turn.text, work.mapping, allowlist, options, prose_report))
        )
    turno = message_count + 1

    # Paso 10: PROMPT.md con el estado de los archivos.
    prompt_md = render_prompt_md(
        turno=turno,
        objetivo=goal_obf,
        mensaje=result.doc.prompt,
        nuevos=nuevos,
        actualizados=actualizados,
        sin_cambios=sin_cambios,
        pedidos=list(work.pending_requests),
        historial=history,
    )

    # Paso 8: escaneo de fugas sobre PROMPT.md y el objetivo (10, paso 8).
    _scan_written_text(prompt_md, work, message, report, prose_report)
    return {
        "result": result,
        "report": report,
        "plans": plans,
        "nuevos": nuevos,
        "actualizados": actualizados,
        "unchanged": unchanged,
        "conflicts": conflicts,
        "sin_cambios": sin_cambios,
        "prompt_md": prompt_md,
        "turno": turno,
    }


def send_turn(
    chat,
    message: str,
    fragments: list,
    options,
    workspace_root: str,
    force: bool = False,
    resolutions: dict = None,
    config: dict = None,
    store=None,
) -> SendResult:
    """Envia un turno en modo carpeta (10, seccion 4).

    Trabaja sobre una copia del chat y solo confirma si todo sale bien.
    Con fugas y force=False devuelve ok=False sin escribir nada. Un
    fallo de ida y vuelta lanza ChatError y no se puede forzar.
    """
    options = options or Options()
    resolutions = resolutions or {}
    config = config or {}
    _validate_cli_filename(config)
    message = _validate_envio(chat, message, fragments)

    work = copy.deepcopy(chat)
    workspace_path = os.path.join(str(workspace_root), work.id)
    allowlist = _build_allowlist(work, options, fragments)
    _prepare_workspace(work, workspace_path)
    composed = _compose_turn(
        work, message, fragments, options, allowlist, workspace_path, resolutions
    )
    report = composed["report"]

    # Paso 9: conflicto sin resolucion: no se escribe nada.
    if composed["conflicts"]:
        return SendResult(
            ok=False,
            report=report,
            written=[],
            unchanged=[],
            conflicts=composed["conflicts"],
            starter_message="",
            error="conflicto de ediciones: elige tu version o la de la IA",
        )

    if report.errors and not force:
        return SendResult(
            ok=False,
            report=report,
            written=[],
            unchanged=[],
            conflicts=[],
            starter_message="",
            error="fugas detectadas: revisa el reporte",
        )

    # Pasos 9 y 10: escritura de archivos y de control.
    written = _write_turn_files(
        work, composed["plans"], workspace_path, composed["prompt_md"], config, composed["turno"]
    )
    work.turns.append(
        Turn(
            n=len(work.turns) + 1,
            role="mensaje",
            text=message,
            at=now_iso(),
            meta={
                "nuevos": list(composed["nuevos"]),
                "actualizados": list(composed["actualizados"]),
                "sin_cambios": list(composed["sin_cambios"]),
            },
        )
    )
    work.workspace_path = workspace_path

    # Paso 11: confirmacion del chat.
    _commit(chat, work)
    if store is not None:
        store.save(chat)
    return SendResult(
        ok=True,
        report=report,
        written=written,
        unchanged=composed["unchanged"],
        conflicts=[],
        starter_message=STARTER_MESSAGE,
        error=None,
    )


def preview_turn(
    chat,
    message: str,
    fragments: list,
    options,
    workspace_root: str,
    config: dict = None,
) -> PreviewResult:
    """Vista previa de un envio (06, seccion 4), sin efectos.

    Ejecuta los mismos pasos que send_turn (ofuscacion, ida y vuelta,
    plan, PROMPT.md y escaneo de fugas) sobre una copia del chat, sin
    escribir en la carpeta de trabajo, sin enviar nada y sin mutar el
    chat. El fallo de ida y vuelta no se devuelve como excepcion: sale
    en el resultado con bloquea=True para que la pagina lo muestre y
    deshabilite el envio.
    """
    options = options or Options()
    config = config or {}
    _validate_cli_filename(config)
    message = _validate_envio(chat, message, fragments)
    work = copy.deepcopy(chat)
    workspace_path = os.path.join(str(workspace_root), work.id)
    allowlist = _build_allowlist(work, options, fragments)
    try:
        composed = _compose_turn(
            work, message, fragments, options, allowlist, workspace_path, {}
        )
    except ChatError as error:
        return PreviewResult(
            ok=False,
            prompt_md="",
            report=Report(),
            nuevos=[],
            actualizados=[],
            sin_cambios=[],
            conflicts=[],
            error=str(error),
            bloquea=True,
        )
    report = composed["report"]
    if composed["conflicts"]:
        ok = False
        error = "conflicto de ediciones: elige tu version o la de la IA"
    elif report.errors:
        ok = False
        error = "fugas detectadas: revisa el reporte"
    else:
        ok = True
        error = None
    return PreviewResult(
        ok=ok,
        prompt_md=composed["prompt_md"],
        report=report,
        nuevos=composed["nuevos"],
        actualizados=composed["actualizados"],
        sin_cambios=composed["sin_cambios"],
        conflicts=composed["conflicts"],
        error=error,
        bloquea=False,
    )


def _prepare_workspace(work, workspace_path: str) -> None:
    """Crea la carpeta y el marcador; reescribe bloques si se perdio (10, 2)."""
    lost = not os.path.isdir(workspace_path)
    os.makedirs(workspace_path, exist_ok=True)
    marker_path = os.path.join(workspace_path, MARKER_NAME)
    if not (os.path.exists(marker_path) or os.path.exists(
            os.path.join(workspace_path, LEGACY_MARKER_NAME))):
        atomic_write_text(marker_path, work.id + "\n")
    if lost:
        for record in work.blocks:
            if record.deleted or not record.versions:
                continue
            atomic_write_text(
                os.path.join(workspace_path, record.file_alias),
                record.versions[-1].obf_text,
            )


def _plan_blocks(work, fragments, obfuscated_blocks, allowlist) -> list:
    """Plan por fragmento (10, pasos 4 y 5).

    Cada plan lleva: fragment, code ofuscado, record (o None),
    file_alias y la accion pendiente (create/write/ia/none).
    """
    plans = []
    # Nombres ya planeados en este mismo envio, para numerar __2, __3...
    planned = []
    for fragment, obf_block in zip(fragments, obfuscated_blocks):
        key = (fragment.filename, fragment.label or "")
        record = None
        for candidate in work.blocks:
            if (
                candidate.filename_real == fragment.filename
                and candidate.label == (fragment.label or "")
                and not candidate.deleted
            ):
                record = candidate
                break
        if record is not None:
            plans.append(
                {
                    "fragment": fragment,
                    "code": obf_block.code,
                    "record": record,
                    "file_alias": record.file_alias,
                    "action": None,
                }
            )
        else:
            base = _file_alias(fragment.filename, work.mapping, allowlist)
            count = sum(
                1
                for candidate in work.blocks
                if candidate.filename_real == fragment.filename
                and not candidate.deleted
            )
            count += sum(
                1
                for plan in plans
                if plan["action"] == "create"
                and plan["fragment"].filename == fragment.filename
            )
            alias = base if count == 0 else _with_suffix(base, count + 1)
            plans.append(
                {
                    "fragment": fragment,
                    "code": obf_block.code,
                    "record": None,
                    "file_alias": alias,
                    "action": "create",
                }
            )
    return plans


def _resolve_plans(work, plans, workspace_path, resolutions):
    """Clasifica cada plan y detecta conflictos (10, paso 9).

    Devuelve (nuevos, actualizados, sin_cambios, conflictos).
    """
    nuevos = []
    actualizados = []
    unchanged = []
    conflicts = []
    for plan in plans:
        record = plan["record"]
        if record is None:
            plan["action"] = "create"
            nuevos.append(plan["file_alias"])
            continue
        last = record.last_version()
        if last is not None and normalize_text(plan["code"]) == normalize_text(
            last.obf_text
        ):
            plan["action"] = "none"
            unchanged.append(plan["file_alias"])
            continue
        current = _read_if_exists(
            os.path.join(workspace_path, record.file_alias)
        )
        if (
            current is not None
            and last is not None
            and normalize_text(current) != normalize_text(last.obf_text)
        ):
            resolution = resolutions.get(record.block_id)
            if resolution == "humano":
                plan["action"] = "write"
                actualizados.append(plan["file_alias"])
            elif resolution == "ia":
                plan["action"] = "ia"
                unchanged.append(plan["file_alias"])
            else:
                plan["action"] = "none"
                conflicts.append(
                    {
                        "block_id": record.block_id,
                        "filename_real": record.filename_real,
                        "label": record.label,
                    }
                )
        else:
            plan["action"] = "write"
            actualizados.append(plan["file_alias"])
    return nuevos, actualizados, unchanged, conflicts


def _scan_written_text(text: str, work, message: str, report, prose_report) -> None:
    """Escaneo de fugas sobre PROMPT.md (10, paso 8).

    Quita los NEW_, busca terminos sensibles, datos de red y palabras
    reales con alias que hayan sobrevivido en el archivo de control. Las
    palabras simples de prosa que ya figuran en plain_words_matching no
    se marcan como fuga (04 E/F: solo son advertencia).
    """
    cleaned = NEW_WORD_RE.sub(" ", normalize_text(text))
    lowered = cleaned.lower()
    seen = set()
    for term in work.terms:
        term = (term or "").strip().lower()
        if len(term) >= 3 and term not in seen:
            seen.add(term)
    for term in sorted(seen):
        if term in lowered:
            _add_once(report.errors, MSG_TERM)
    for message in network_findings(cleaned):
        _add_once(report.errors, message)
    # Solo se excusan las palabras en minuscula; un nombre con mayuscula
    # inicial siempre se reemplaza, asi que si sobrevive es fuga.
    plain = set(
        word
        for word in report.plain_words_matching + prose_report.plain_words_matching
        if not word[:1].isupper()
    )
    real_text = work.goal or ""
    real_text += "\n" + message
    for turn in work.turns:
        if turn.role == "mensaje":
            real_text += "\n" + turn.text
    # WORD_RE solo da palabras de [A-Za-z0-9_]: coinciden con la regex de
    # palabra completa exactamente cuando son una tira maximal de
    # caracteres de palabra del texto.
    present = set(WORDS_RUN_RE.findall(cleaned))
    for word in sorted(set(WORD_RE.findall(real_text))):
        if len(word) < 3 or word.startswith("NEW_") or word in plain:
            continue
        if work.mapping.alias_of(word) is None:
            continue
        if word in present:
            _add_once(report.errors, MSG_NAME)


def _write_turn_files(work, plans, workspace_path, prompt_md, config, turno) -> list:
    """Escribe archivos de fragmentos y de control (10, pasos 9 y 10)."""
    written = []
    for plan in plans:
        target = os.path.join(workspace_path, plan["file_alias"])
        if plan["action"] == "create":
            record = BlockRecord(
                block_id=_next_block_id(work),
                filename_real=plan["fragment"].filename,
                label=plan["fragment"].label or "",
                file_alias=plan["file_alias"],
            )
            work.blocks.append(record)
            record.add_version("humano", plan["code"], turno)
            atomic_write_text(target, plan["code"])
            written.append(plan["file_alias"])
        elif plan["action"] == "write":
            record = plan["record"]
            record.deleted = False
            record.add_version("humano", plan["code"], turno)
            atomic_write_text(target, plan["code"])
            written.append(plan["file_alias"])
        elif plan["action"] == "ia":
            record = plan["record"]
            current = _read_if_exists(target)
            if current is None:
                current = record.last_version().obf_text
            record.add_version("ia", current, turno)
    instructions = load_folder_instructions()
    atomic_write_text(os.path.join(workspace_path, "INSTRUCCIONES.md"), instructions)
    written.append("INSTRUCCIONES.md")
    atomic_write_text(os.path.join(workspace_path, "PROMPT.md"), prompt_md)
    written.append("PROMPT.md")
    cli_name = (config or {}).get("cli_instructions_filename")
    control_names = list(CONTROL_FILES)
    if cli_name:
        cli_name = str(cli_name)
        atomic_write_text(os.path.join(workspace_path, cli_name), instructions)
        written.append(cli_name)
        control_names.append(cli_name)
    for name in control_names:
        work.control_hashes[name] = _sha256(os.path.join(workspace_path, name))
    return written


def _commit(chat, work) -> None:
    """Reemplaza el estado del chat por el de la copia confirmada."""
    for key, value in vars(work).items():
        setattr(chat, key, value)


# ----------------------------------------------------------------------
# collect_changes (10, seccion 5)
# ----------------------------------------------------------------------


def collect_changes(chat, config: dict = None, store=None) -> CollectResult:
    """Recoge los cambios de la carpeta de trabajo (10, seccion 5).

    Es idempotente: sin cambios nuevos, todo sale sin_cambios y no se
    agregan versiones ni turnos.
    """
    if chat.status != STATUS_ACTIVE:
        raise ChatError(ARCHIVED_MESSAGE)
    result = CollectResult()
    workspace_path = chat.workspace_path
    if not workspace_path or not os.path.isdir(workspace_path):
        result.warnings.append("advertencia: la carpeta de trabajo no existe")
        return result
    ignore = set((config or {}).get("ignore_files") or [])
    control = set(chat.control_hashes) | set(CONTROL_FILES)
    files_info = _list_workspace_files(
        chat, workspace_path, control, ignore, result
    )
    version_turn = _version_turn(chat)
    now = now_iso()
    changed = False

    for record in list(chat.blocks):
        if record.deleted:
            continue
        name = record.file_alias
        if name not in files_info:
            record.deleted = True
            changed = True
            _add_once(
                result.warnings, "advertencia: falta el archivo de un bloque"
            )
            result.files.append(
                FileChange("borrado", record.block_id, record.filename_real, name, "", "")
            )
            continue
        text = files_info.pop(name)
        last = record.last_version()
        if last is not None and normalize_text(text) == normalize_text(last.obf_text):
            result.files.append(
                FileChange(
                    "sin_cambios", record.block_id, record.filename_real, name, "", ""
                )
            )
            continue
        lenguaje = lenguajes.para_archivo(record.filename_real)
        before = restore_code(last.obf_text if last else "", chat.mapping, lenguaje)
        after = restore_code(text, chat.mapping, lenguaje)
        _accumulate(result, after)
        _accumulate_secondary(result, before)
        diff = "\n".join(
            difflib.unified_diff(
                before.text.splitlines(),
                after.text.splitlines(),
                fromfile="%s (antes)" % record.filename_real,
                tofile="%s (despues)" % record.filename_real,
                lineterm="",
                n=3,
            )
        )
        record.add_version("ia", text, version_turn)
        changed = True
        result.files.append(
            FileChange(
                "modificado", record.block_id, record.filename_real, name, diff, after.text
            )
        )

    for name in sorted(files_info):
        text = files_info[name]
        if name.startswith("NEW_"):
            record = BlockRecord(
                block_id=_next_block_id(chat),
                filename_real=name,
                label="",
                file_alias=name,
                is_new=True,
            )
            after = restore_code(text, chat.mapping, lenguajes.para_archivo(name))
            _accumulate(result, after)
            record.add_version("ia", text, version_turn)
            chat.blocks.append(record)
            changed = True
            result.files.append(
                FileChange("nuevo", record.block_id, name, name, "", after.text)
            )
        elif name in chat.unexpected:
            result.files.append(
                FileChange("sin_cambios", None, name, name, "", "")
            )
        else:
            _add_once(chat.unexpected, name)
            _add_once(result.warnings, "advertencia: archivo inesperado")
            changed = True
            result.files.append(FileChange("inesperado", None, name, name, "", ""))

    response_text = _read_if_exists(os.path.join(workspace_path, RESPONSE_FILENAME))
    response_same = False
    if response_text is None:
        _add_once(result.warnings, "advertencia: la IA no escribio RESPUESTA.md")
    else:
        notes_obf, requests_obf = _parse_response(response_text)
        if notes_obf:
            restored = restore_prose(notes_obf, chat.mapping)
            result.notes = restored.text
            _accumulate(result, restored)
        for line in requests_obf:
            restored = restore_prose(line, chat.mapping)
            result.requests.append(restored.text)
            _accumulate(result, restored)
        chat.pending_requests = list(requests_obf)
        response_same = response_text == _last_response_text(chat)

    for name in sorted(chat.control_hashes):
        path = os.path.join(workspace_path, name)
        if not os.path.isfile(path):
            continue
        try:
            if _sha256(path) != chat.control_hashes[name]:
                _add_once(
                    result.warnings,
                    "advertencia: la IA modifico un archivo de control",
                )
        except OSError:
            continue

    if changed or not response_same:
        chat.turns.append(
            Turn(
                n=len(chat.turns) + 1,
                role="respuesta",
                text=response_text or "",
                at=now,
                meta={},
            )
        )
        chat.updated = now
        if store is not None:
            store.save(chat)
    return result


def _list_workspace_files(chat, workspace_path: str, control: set, ignore: set, result) -> dict:
    """Lista los archivos de primer nivel a revisar (10, paso 1).

    Las subcarpetas se reportan una sola vez como inesperadas; en las
    recolecciones siguientes salen sin_cambios (idempotencia).
    """
    files_info = {}
    for name in sorted(os.listdir(workspace_path)):
        path = os.path.join(workspace_path, name)
        if os.path.isdir(path):
            if name in chat.unexpected:
                result.files.append(
                    FileChange("sin_cambios", None, name, name, "", "")
                )
            else:
                _add_once(chat.unexpected, name)
                _add_once(result.warnings, "advertencia: hay una subcarpeta inesperada")
                result.files.append(FileChange("inesperado", None, name, name, "", ""))
            continue
        if (
            name.startswith(".")
            or name in control
            or name == RESPONSE_FILENAME
            or name in ignore
        ):
            continue
        if os.path.getsize(path) > MAX_FILE_BYTES:
            _add_once(result.warnings, "advertencia: archivo grande ignorado")
            continue
        text = _read_if_exists(path)
        if text is None:
            continue
        files_info[name] = text
    return files_info


def _parse_response(text: str):
    """Partes Notas y Pedidos de RESPUESTA.md, sin restaurar (10, 5)."""
    notes = []
    requests = []
    section = None
    for line in (text or "").split("\n"):
        if NOTES_RE.match(line):
            section = "notas"
            continue
        if REQUESTS_RE.match(line):
            section = "pedidos"
            continue
        if section is not None and HEADER_RE.match(line):
            section = None
            continue
        if section == "notas":
            notes.append(line)
        elif section == "pedidos":
            if line.strip().startswith("- "):
                requests.append(line.strip())
    return "\n".join(notes).strip("\n"), requests


def _last_response_text(chat):
    """Texto de la ultima respuesta guardada, o None si no hay."""
    for turn in reversed(chat.turns):
        if turn.role == "respuesta":
            return turn.text
    return None


# ----------------------------------------------------------------------
# Lista de NEW_ pendientes (10, seccion 6)
# ----------------------------------------------------------------------


def new_names_pending(chat) -> dict:
    """Nombres NEW_ en la ultima version de cada bloque (10, 6).

    Devuelve NEW_x -> lista de nombres reales de archivo donde aparece,
    menos los que el humano ya renombro (chat.resolved_new).
    """
    pending = {}
    for record in chat.blocks:
        if record.deleted or not record.versions:
            continue
        for token in tokenize(record.versions[-1].obf_text):
            if token.type == TOKEN_IDENT and token.text.startswith("NEW_"):
                bucket = pending.setdefault(token.text, [])
                _add_once(bucket, record.filename_real)
    return {
        name: files for name, files in pending.items() if name not in chat.resolved_new
    }
