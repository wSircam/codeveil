"""Folder mode: send_turn, collect_changes and new_names_pending.

send_turn obfuscates the message and the fragments with the chat map,
checks the round trip, scans for leaks over everything it is going to
write and only then writes the files in the work folder. The whole turn
works on a copy of the chat; the real chat is only updated if
everything went well. No real text, map or chat JSON is written inside
the work folder.

collect_changes walks the first level of the folder, classifies the
files (modified, new, deleted, unchanged, unexpected), restores
RESPONSE.md and adds the response turn. It is idempotent: a second
collection without changes adds no versions or turns.
"""

from __future__ import annotations

import copy
import difflib
import hashlib
import os
import re
from dataclasses import dataclass, field

from .errors import EDIT_CONFLICT_ERROR, LEAKS_ERROR, ErrorCode
from .chats import (
    archived_error,
    MARKER_NAME,
    STATUS_ACTIVE,
    BlockRecord,
    ChatError,
    Turn,
    atomic_write_text,
    normalize_text,
    now_iso,
)
from . import languages
from .languages import profiles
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

CONTROL_FILES = ("INSTRUCTIONS.md", "PROMPT.md")
RESPONSE_FILENAME = "RESPONSE.md"
RESERVED_LOWER = frozenset(
    ("prompt.md", "instructions.md", "response.md", "prompt", "notes", "request")
)
MAX_FILE_BYTES = 1024 * 1024
WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
WORDS_RUN_RE = re.compile(r"\w+")
NOTES_RE = re.compile(r"^##\s*notes\s*$", re.IGNORECASE)
REQUESTS_RE = re.compile(r"^##\s*requests\s*$", re.IGNORECASE)
HEADER_RE = re.compile(r"^##\s")
BLOCK_ID_RE = re.compile(r"^b(\d+)$")


@dataclass
class Fragment:
    """Code fragment the human sends."""

    filename: str
    code: str
    label: str = ""
    mode: str = "auto"


@dataclass
class SendResult:
    """Result of send_turn."""

    ok: bool
    report: Report
    written: list
    unchanged: list
    conflicts: list
    starter_message: str
    error: str


@dataclass
class FileChange:
    """Change detected in a file of the folder."""

    status: str
    block_id: object
    name_real: str
    name_alias: str
    diff: str
    after_real: str


@dataclass
class CollectResult:
    """Result of collect_changes."""

    files: list = field(default_factory=list)
    notes: str = ""
    requests: list = field(default_factory=list)
    new_names: dict = field(default_factory=dict)
    unknown_aliases: list = field(default_factory=list)
    suspicious: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


@dataclass
class PreviewResult:
    """Preview of a send, without effects."""

    ok: bool
    prompt_md: str
    report: Report
    new: list
    updated: list
    unchanged: list
    conflicts: list
    error: str
    blocking: bool = False


def _add_once(items: list, value) -> None:
    """Adds value if it is not there (order of first appearance)."""
    if value not in items:
        items.append(value)


def _validate_name(value: str, kind: str, allow_empty: bool = False) -> str:
    """Validates a file name or label."""
    name = (value or "").strip()
    if not name:
        if allow_empty:
            return ""
        raise ChatError(ErrorCode.NAME_EMPTY, "%s is empty" % kind, {"kind": kind})
    if any(ch in name for ch in ("/", "\\", "\x00")) or ".." in name:
        raise ChatError(
            ErrorCode.NAME_HAS_SEPARATORS,
            "%s has separators or double dots" % kind, {"kind": kind})
    if name.lower() in RESERVED_LOWER or name.startswith("."):
        raise ChatError(ErrorCode.NAME_RESERVED, "%s is reserved" % kind, {"kind": kind})
    return name


def _validate_cli_filename(config: dict) -> None:
    """The name of the CLI instructions file must be simple."""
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
        raise ChatError(ErrorCode.INVALID_CLI_FILENAME, "invalid CLI instructions file name")


def _split_filename(filename: str):
    """Splits Stem.ext; without an extension the ext is .kt."""
    index = filename.rfind(".")
    if index <= 0:
        return filename, ".kt"
    return filename[:index], filename[index:]


def _file_alias(filename_real: str, mapping, allowlist) -> str:
    """Base alias name of a real file."""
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
    """Second block of a file: Cls1.kt -> Cls1__2.kt."""
    dot = base_alias.rfind(".")
    if dot <= 0:
        return "%s__%d" % (base_alias, index)
    return "%s__%d%s" % (base_alias[:dot], index, base_alias[dot:])


def _build_allowlist(chat, options: Options, fragments=()):
    """Allowlist of the chat with its terms (the same one obfuscate uses).

    Activates the languages of the chat blocks and of the new fragments,
    but only those of the chat profile: an Android chat never keeps names
    through the Swift lists or the other way around. It does not activate
    the whole profile: a Kotlin-only send does not add the XML lists
    (attributes and styles), which would leave names such as `title` or
    `destination` unobfuscated in the code. With none, Kotlin remains.
    """
    from .allowlist import Allowlist

    profile = profiles.for_chat(chat)
    names = [r.filename_real for r in chat.blocks if not r.deleted]
    names += [fragment.filename for fragment in fragments or ()]
    names = [name for name in names if profile.accepts(name)]
    return Allowlist.load_default(
        terms=tuple(chat.terms),
        extra_keep=options.extra_keep,
        force_obfuscate=options.force_obfuscate,
        keep_short_names=options.keep_short_names,
        max_short_len=options.max_short_len,
        active_languages=languages.ids_for_files(names),
    )


def _next_block_id(chat) -> str:
    """Next block id: b1, b2, ..."""
    top = 0
    for record in chat.blocks:
        match = BLOCK_ID_RE.match(record.block_id or "")
        if match:
            top = max(top, int(match.group(1)))
    return "b%d" % (top + 1)


def _message_number(chat) -> int:
    """Number of the next human message."""
    return sum(1 for turn in chat.turns if turn.role == "message") + 1


def _version_turn(chat) -> int:
    """Sequential number for block versions."""
    return len(chat.turns) + 1


def _read_if_exists(path: str):
    """Content of a file or None if it does not exist or reading fails."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return None


def _sha256(path: str) -> str:
    """Sha256 of the content of a file."""
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def _accumulate(result: CollectResult, restore_result) -> None:
    """Gathers the data of a RestoreResult into the CollectResult."""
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
    """Like _accumulate, but without counting NEW_ (they already count in the after version)."""
    for item in restore_result.unknown_aliases:
        _add_once(result.unknown_aliases, item)
    for item in restore_result.suspicious:
        if item not in result.suspicious:
            result.suspicious.append(item)
    for item in restore_result.warnings:
        _add_once(result.warnings, item)


# ----------------------------------------------------------------------
# send_turn
# ----------------------------------------------------------------------


def _validate_send(chat, message: str, fragments: list) -> str:
    """Validations common to a send; ChatError if it fails."""
    if chat.status != STATUS_ACTIVE:
        raise archived_error()
    message = message or ""
    if not message.strip() and not fragments:
        raise ChatError(
            ErrorCode.EMPTY_SEND, "empty send: the message and the fragments are missing")
    profile = profiles.for_chat(chat)
    existing_keys = {
        (record.filename_real, record.label) for record in chat.blocks
        if not record.deleted
    }
    for fragment in fragments or []:
        _validate_name(fragment.filename, "file name")
        if languages.by_filename(fragment.filename) is None:
            raise ChatError(
                ErrorCode.UNSUPPORTED_EXTENSION,
                languages.unsupported_message(fragment.filename),
                {"filename": fragment.filename})
        if not profile.accepts(fragment.filename):
            raise ChatError(
                ErrorCode.EXTENSION_NOT_IN_PROFILE,
                profile.not_allowed_message(fragment.filename),
                {"filename": fragment.filename, "profile": profile.id})
        _validate_name(fragment.label or "", "label", allow_empty=True)
        mode = fragment.mode or "auto"
        if mode not in ("auto", "update", "new"):
            raise ChatError(ErrorCode.INVALID_FRAGMENT_MODE, "invalid fragment mode")
        key = (fragment.filename, fragment.label or "")
        if mode == "new" and key in existing_keys:
            raise ChatError(
                ErrorCode.LABEL_EXISTS, "the label already exists: use another label")
        if mode == "update" and key not in existing_keys:
            raise ChatError(
                ErrorCode.BLOCK_TO_UPDATE_MISSING, "the block to update does not exist")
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
    """Steps 5 to 8 of a send, without writing anything.

    Obfuscates, checks the round trip, plans blocks, classifies
    conflicts, re-obfuscates goal and history, builds PROMPT.md and scans
    for leaks. Mutates work.mapping (it is a copy of the chat). The
    returned text is exactly the PROMPT.md that send_turn will write.
    """
    doc = InputDoc(
        prompt=message,
        blocks=[Block(fragment.filename, fragment.code) for fragment in fragments],
        terms=list(work.terms),
    )
    result = obfuscate(doc, options, mapping=work.mapping, allowlist=allowlist)
    report = result.report

    # Round-trip check; it cannot be forced.
    for fragment, obf_block in zip(fragments, result.doc.blocks):
        failure = check_roundtrip(
            fragment.code, obf_block.code, work.mapping,
            languages.for_file(fragment.filename),
        )
        if failure is not None:
            raise ChatError(ErrorCode.ROUNDTRIP_FAILED, failure)

    # Plan per fragment with its alias name.
    plans = _plan_blocks(work, fragments, result.doc.blocks, allowlist)

    # Conflicts and classification (new, updated, unchanged).
    new, updated, unchanged, conflicts = _resolve_plans(
        work, plans, workspace_path, resolutions
    )
    plan_aliases = {plan["file_alias"] for plan in plans}
    all_unchanged = sorted(
        set(unchanged)
        | set(
            record.file_alias
            for record in work.blocks
            if not record.deleted and record.file_alias not in plan_aliases
        )
    )

    # Goal, history and requests with the already updated map.
    prose_report = Report()
    goal_obf = transform_prose(
        work.goal or "", work.mapping, allowlist, options, prose_report
    )
    history = []
    message_count = 0
    for turn in work.turns:
        if turn.role != "message":
            continue
        message_count += 1
        history.append(
            (message_count, transform_prose(turn.text, work.mapping, allowlist, options, prose_report))
        )
    turn_number = message_count + 1

    # PROMPT.md with the state of the files.
    prompt_md = render_prompt_md(
        turn=turn_number,
        goal=goal_obf,
        message=result.doc.prompt,
        new=new,
        updated=updated,
        unchanged=all_unchanged,
        requests=list(work.pending_requests),
        history=history,
    )

    # Leak scan over PROMPT.md and the goal.
    _scan_written_text(prompt_md, work, message, report, prose_report)
    return {
        "result": result,
        "report": report,
        "plans": plans,
        "new": new,
        "updated": updated,
        "unchanged": unchanged,
        "conflicts": conflicts,
        "all_unchanged": all_unchanged,
        "prompt_md": prompt_md,
        "turn_number": turn_number,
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
    """Sends a turn in folder mode.

    Works on a copy of the chat and only commits if everything goes
    well. With leaks and force=False it returns ok=False without writing
    anything. A round-trip failure raises ChatError and cannot be forced.
    """
    options = options or Options()
    resolutions = resolutions or {}
    config = config or {}
    _validate_cli_filename(config)
    message = _validate_send(chat, message, fragments)

    work = copy.deepcopy(chat)
    workspace_path = os.path.join(str(workspace_root), work.id)
    allowlist = _build_allowlist(work, options, fragments)
    _prepare_workspace(work, workspace_path)
    composed = _compose_turn(
        work, message, fragments, options, allowlist, workspace_path, resolutions
    )
    report = composed["report"]

    # Unresolved conflict: nothing is written.
    if composed["conflicts"]:
        return SendResult(
            ok=False,
            report=report,
            written=[],
            unchanged=[],
            conflicts=composed["conflicts"],
            starter_message="",
            error=EDIT_CONFLICT_ERROR,
        )

    if report.errors and not force:
        return SendResult(
            ok=False,
            report=report,
            written=[],
            unchanged=[],
            conflicts=[],
            starter_message="",
            error=LEAKS_ERROR,
        )

    # Writing of files and control files.
    written = _write_turn_files(
        work, composed["plans"], workspace_path, composed["prompt_md"], config, composed["turn_number"]
    )
    work.turns.append(
        Turn(
            n=len(work.turns) + 1,
            role="message",
            text=message,
            at=now_iso(),
            meta={
                "new": list(composed["new"]),
                "updated": list(composed["updated"]),
                "unchanged": list(composed["all_unchanged"]),
            },
        )
    )
    work.workspace_path = workspace_path

    # Commit of the chat.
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
    """Preview of a send, without effects.

    Runs the same steps as send_turn (obfuscation, round trip, plan,
    PROMPT.md and leak scan) on a copy of the chat, without writing to
    the work folder, without sending anything and without mutating the
    chat. A round-trip failure is not raised as an exception: it comes
    out in the result with blocking=True so the page shows it and
    disables sending.
    """
    options = options or Options()
    config = config or {}
    _validate_cli_filename(config)
    message = _validate_send(chat, message, fragments)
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
            new=[],
            updated=[],
            unchanged=[],
            conflicts=[],
            error=error.payload(),
            blocking=True,
        )
    report = composed["report"]
    if composed["conflicts"]:
        ok = False
        error = EDIT_CONFLICT_ERROR
    elif report.errors:
        ok = False
        error = LEAKS_ERROR
    else:
        ok = True
        error = None
    return PreviewResult(
        ok=ok,
        prompt_md=composed["prompt_md"],
        report=report,
        new=composed["new"],
        updated=composed["updated"],
        unchanged=composed["all_unchanged"],
        conflicts=composed["conflicts"],
        error=error,
        blocking=False,
    )


def _prepare_workspace(work, workspace_path: str) -> None:
    """Creates the folder and the marker; rewrites the blocks if it was lost."""
    lost = not os.path.isdir(workspace_path)
    os.makedirs(workspace_path, exist_ok=True)
    marker_path = os.path.join(workspace_path, MARKER_NAME)
    if not os.path.exists(marker_path):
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
    """Plan per fragment.

    Each plan carries: fragment, obfuscated code, record (or None),
    file_alias and the pending action (create/write/ai/none).
    """
    plans = []
    # Names already planned in this same send, to number __2, __3...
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
    """Classifies each plan and detects conflicts.

    Returns (new, updated, unchanged, conflicts).
    """
    new = []
    updated = []
    unchanged = []
    conflicts = []
    for plan in plans:
        record = plan["record"]
        if record is None:
            plan["action"] = "create"
            new.append(plan["file_alias"])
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
            if resolution == "human":
                plan["action"] = "write"
                updated.append(plan["file_alias"])
            elif resolution == "ai":
                plan["action"] = "ai"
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
            updated.append(plan["file_alias"])
    return new, updated, unchanged, conflicts


def _scan_written_text(text: str, work, message_text: str, report, prose_report) -> None:
    """Leak scan over PROMPT.md.

    Removes the NEW_ names and looks for sensitive terms, network data
    and real words with aliases that survived in the control file. Plain
    prose words already listed in plain_words_matching are not flagged as
    a leak (they are only a warning).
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
    for finding in network_findings(cleaned):
        _add_once(report.errors, finding)
    # Only lowercase words are excused; a name with an initial capital is
    # always replaced, so if it survives it is a leak.
    plain = set(
        word
        for word in report.plain_words_matching + prose_report.plain_words_matching
        if not word[:1].isupper()
    )
    real_text = work.goal or ""
    real_text += "\n" + message_text
    for turn in work.turns:
        if turn.role == "message":
            real_text += "\n" + turn.text
    # WORD_RE only gives words of [A-Za-z0-9_]: they match the whole-word
    # regex exactly when they are a maximal run of word characters of the
    # text.
    present = set(WORDS_RUN_RE.findall(cleaned))
    for word in sorted(set(WORD_RE.findall(real_text))):
        if len(word) < 3 or word.startswith("NEW_") or word in plain:
            continue
        if work.mapping.alias_of(word) is None:
            continue
        if word in present:
            _add_once(report.errors, MSG_NAME)


def _write_turn_files(work, plans, workspace_path, prompt_md, config, turn_number) -> list:
    """Writes fragment files and control files."""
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
            record.add_version("human", plan["code"], turn_number)
            atomic_write_text(target, plan["code"])
            written.append(plan["file_alias"])
        elif plan["action"] == "write":
            record = plan["record"]
            record.deleted = False
            record.add_version("human", plan["code"], turn_number)
            atomic_write_text(target, plan["code"])
            written.append(plan["file_alias"])
        elif plan["action"] == "ai":
            record = plan["record"]
            current = _read_if_exists(target)
            if current is None:
                current = record.last_version().obf_text
            record.add_version("ai", current, turn_number)
    instructions = load_folder_instructions()
    atomic_write_text(os.path.join(workspace_path, "INSTRUCTIONS.md"), instructions)
    written.append("INSTRUCTIONS.md")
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
    """Replaces the chat state with that of the committed copy."""
    for key, value in vars(work).items():
        setattr(chat, key, value)


# ----------------------------------------------------------------------
# collect_changes
# ----------------------------------------------------------------------


def collect_changes(chat, config: dict = None, store=None) -> CollectResult:
    """Collects the changes of the work folder.

    It is idempotent: without new changes, everything comes out
    unchanged and no versions or turns are added.
    """
    if chat.status != STATUS_ACTIVE:
        raise archived_error()
    result = CollectResult()
    workspace_path = chat.workspace_path
    if not workspace_path or not os.path.isdir(workspace_path):
        result.warnings.append("warning: the work folder does not exist")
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
                result.warnings, "warning: a block file is missing"
            )
            result.files.append(
                FileChange("deleted", record.block_id, record.filename_real, name, "", "")
            )
            continue
        text = files_info.pop(name)
        last = record.last_version()
        if last is not None and normalize_text(text) == normalize_text(last.obf_text):
            result.files.append(
                FileChange(
                    "unchanged", record.block_id, record.filename_real, name, "", ""
                )
            )
            continue
        language = languages.for_file(record.filename_real)
        before = restore_code(last.obf_text if last else "", chat.mapping, language)
        after = restore_code(text, chat.mapping, language)
        _accumulate(result, after)
        _accumulate_secondary(result, before)
        diff = "\n".join(
            difflib.unified_diff(
                before.text.splitlines(),
                after.text.splitlines(),
                fromfile="%s (before)" % record.filename_real,
                tofile="%s (after)" % record.filename_real,
                lineterm="",
                n=3,
            )
        )
        record.add_version("ai", text, version_turn)
        changed = True
        result.files.append(
            FileChange(
                "modified", record.block_id, record.filename_real, name, diff, after.text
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
            after = restore_code(text, chat.mapping, languages.for_file(name))
            _accumulate(result, after)
            record.add_version("ai", text, version_turn)
            chat.blocks.append(record)
            changed = True
            result.files.append(
                FileChange("new", record.block_id, name, name, "", after.text)
            )
        elif name in chat.unexpected:
            result.files.append(
                FileChange("unchanged", None, name, name, "", "")
            )
        else:
            _add_once(chat.unexpected, name)
            _add_once(result.warnings, "warning: unexpected file")
            changed = True
            result.files.append(FileChange("unexpected", None, name, name, "", ""))

    response_text = _read_if_exists(os.path.join(workspace_path, RESPONSE_FILENAME))
    response_same = False
    if response_text is None:
        _add_once(result.warnings, "warning: the AI did not write RESPONSE.md")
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
                    "warning: the AI modified a control file",
                )
        except OSError:
            continue

    if changed or not response_same:
        chat.turns.append(
            Turn(
                n=len(chat.turns) + 1,
                role="response",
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
    """Lists the first-level files to review.

    Subfolders are reported only once as unexpected; in the following
    collections they come out unchanged (idempotence).
    """
    files_info = {}
    for name in sorted(os.listdir(workspace_path)):
        path = os.path.join(workspace_path, name)
        if os.path.isdir(path):
            if name in chat.unexpected:
                result.files.append(
                    FileChange("unchanged", None, name, name, "", "")
                )
            else:
                _add_once(chat.unexpected, name)
                _add_once(result.warnings, "warning: there is an unexpected subfolder")
                result.files.append(FileChange("unexpected", None, name, name, "", ""))
            continue
        if (
            name.startswith(".")
            or name in control
            or name == RESPONSE_FILENAME
            or name in ignore
        ):
            continue
        if os.path.getsize(path) > MAX_FILE_BYTES:
            _add_once(result.warnings, "warning: large file ignored")
            continue
        text = _read_if_exists(path)
        if text is None:
            continue
        files_info[name] = text
    return files_info


def _parse_response(text: str):
    """Notes and Requests parts of RESPONSE.md, without restoring."""
    notes = []
    requests = []
    section = None
    for line in (text or "").split("\n"):
        if NOTES_RE.match(line):
            section = "notes"
            continue
        if REQUESTS_RE.match(line):
            section = "requests"
            continue
        if section is not None and HEADER_RE.match(line):
            section = None
            continue
        if section == "notes":
            notes.append(line)
        elif section == "requests":
            if line.strip().startswith("- "):
                requests.append(line.strip())
    return "\n".join(notes).strip("\n"), requests


def _last_response_text(chat):
    """Text of the last saved response, or None if there is none."""
    for turn in reversed(chat.turns):
        if turn.role == "response":
            return turn.text
    return None


# ----------------------------------------------------------------------
# List of pending NEW_ names
# ----------------------------------------------------------------------


def new_names_pending(chat) -> dict:
    """NEW_ names in the last version of each block.

    Returns NEW_x -> list of real file names where it appears, minus
    those the human already renamed (chat.resolved_new).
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
