"""Chats: data model, storage and path validation.

A Chat holds its alias map, its turn history and its block ledger. The
real texts of the human (goal and messages) are stored as real text in
the chat JSON, which lives only in CODEVEIL_HOME; code is stored only
obfuscated in the block versions. ChatStore saves one JSON per chat in
home/chats with an atomic write and 0o600 permissions when the system
allows it. Reads, saves and deletes of the same chat file are serialized
by a per-file lock shared by every store of the process, and retried
while Windows reports the file as in use by another process.

check_paths validates the location of CODEVEIL_HOME at startup, rejects
the dangerous ones with ChatError and creates a missing home readable only
by the current user (see codeveil.home_perms).
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from ..configuration.config import REASONING_EFFORT
from ..errors import AppError, ErrorCode
from ..home_perms import ensure_home
from ..core.mapping import Mapping
from .. import migrations

CHAT_ID_RE = r"^\d{8}-\d{6}-[0-9a-f]{4}$"
CHAT_VERSION = migrations.CHAT.current
TIME_FORMAT = "%Y-%m-%dT%H:%M:%S"
MAX_VERSIONS = 5

# Only two states: active or archived (read-only).
STATUS_ACTIVE = "active"
STATUS_ARCHIVED = "archived"
ARCHIVED_MESSAGE = "chat archived: unarchive it to continue"


def archived_error():
    """The ChatError raised when writing to an archived chat."""
    return ChatError(ErrorCode.CHAT_ARCHIVED, ARCHIVED_MESSAGE)


def chat_reasoning(value):
    """Validated reasoning override of a chat (low, medium or high).

    None, "" and "default" mean no override (the model's default level,
    set in Settings). Anything else outside REASONING_EFFORT is a
    ChatError."""
    if value is None or value == "" or value == "default":
        return None
    if not isinstance(value, str) or value not in REASONING_EFFORT:
        raise ChatError(ErrorCode.INVALID_CHAT_REASONING, "invalid chat reasoning level")
    return value


# Provisional title of a new chat until the automatic one arrives.
NEW_CHAT_TITLE = "New chat"


class ChatError(AppError):
    """Error of chats and sends.

    Messages never include code or real names.
    """


def now_iso() -> str:
    """Current moment in ISO 8601 UTC."""
    return datetime.now(timezone.utc).strftime(TIME_FORMAT)


def normalize_text(text: str) -> str:
    """Normalizes line breaks and removes the trailing ones."""
    return (text or "").replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")


# Waits (s) between the attempts of a file operation that Windows refused
# with PermissionError because another handle (a reader in this process,
# an indexer or an antivirus) had the file open. About one second in total.
_SHARING_RETRY_DELAYS = (0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.4)


def retry_sharing(operation):
    """Runs operation(), retrying a PermissionError on Windows.

    Windows refuses to replace, delete or (while it is being replaced)
    open a file that another handle has open; the condition is
    transient, so the operation is retried for about a second. On other
    systems a PermissionError is real and is raised at once."""
    if os.name != "nt":
        return operation()
    for delay in _SHARING_RETRY_DELAYS:
        try:
            return operation()
        except PermissionError:
            time.sleep(delay)
    return operation()


# One lock per chat file, shared by every ChatStore of the process: it
# serializes the short file operations (read, replace, delete) of the same
# chat so that a read never holds the file open while it is replaced or
# deleted (Windows refuses both).
_FILE_LOCKS = {}
_FILE_LOCKS_GUARD = threading.Lock()


def _file_lock(path: str):
    key = os.path.normcase(os.path.abspath(path))
    with _FILE_LOCKS_GUARD:
        return _FILE_LOCKS.setdefault(key, threading.Lock())


def atomic_write_text(path: str, text: str, restricted: bool = False) -> None:
    """Atomic UTF-8 write.

    The temporary file is created in the SAME folder as the destination
    and replaced with os.replace (retried while Windows reports the
    destination as in use). With restricted=True chmod 0o600 is
    requested for the temporary file (the system may ignore it).
    """
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, mode=0o700, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=directory, delete=False, newline=""
    )
    try:
        with handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if restricted:
            try:
                os.chmod(handle.name, 0o600)
            except OSError:
                pass
        retry_sharing(lambda: os.replace(handle.name, path))
    except BaseException:
        try:
            os.unlink(handle.name)
        except OSError:
            pass
        raise


@dataclass
class BlockVersion:
    """A saved version of the obfuscated text of a block."""

    n: int
    origin: str
    obf_text: str
    turn: int


def display_name(filename: str, label: str = "") -> str:
    """Local name of a block: "label/File.kt", or the file name alone
    without a label. A label is the shortest folder suffix that tells files
    with the same name apart (ui_logic.attachments.display_name builds the
    same text). Never sent to the AI: it only sees the block alias."""
    return "%s/%s" % (label, filename) if label else filename


@dataclass
class BlockRecord:
    """State of a block: file, label and versions."""

    block_id: str
    filename_real: str
    label: str = ""
    file_alias: str = ""
    is_new: bool = False
    deleted: bool = False
    versions: list = field(default_factory=list)
    # Variant of the block's language ("" = generic); the language itself
    # always comes from the extension of filename_real.
    variant: str = ""
    # Local path of the file the block was attached from ("" for typed
    # snippets and older chats). Local only: it identifies the file when it
    # is attached again and is never sent to the AI.
    source: str = ""

    @property
    def display_name(self) -> str:
        """Name shown in the app (display_name)."""
        return display_name(self.filename_real, self.label)

    def last_version(self):
        """Last saved version, or None if it has none."""
        return self.versions[-1] if self.versions else None

    def add_version(self, origin: str, obf_text: str, turn: int) -> BlockVersion:
        """Adds a version and keeps only the last 5."""
        previous = self.versions[-1] if self.versions else None
        version = BlockVersion(
            n=(previous.n + 1) if previous is not None else 1,
            origin=origin,
            obf_text=obf_text,
            turn=turn,
        )
        self.versions.append(version)
        if len(self.versions) > MAX_VERSIONS:
            del self.versions[: len(self.versions) - MAX_VERSIONS]
        return version


@dataclass
class Turn:
    """A turn: a human message or an AI response."""

    n: int
    role: str
    text: str
    at: str
    meta: dict = field(default_factory=dict)


@dataclass
class Chat:
    """Complete state of a chat."""

    id: str
    title: str
    goal: str
    status: str
    terms: list
    mapping: "Mapping"
    blocks: list = field(default_factory=list)
    turns: list = field(default_factory=list)
    resolved_new: list = field(default_factory=list)
    created: str = field(default_factory=now_iso)
    updated: str = field(default_factory=now_iso)
    # Moment it was archived (ISO UTC) or None if it is active.
    archived_at: str = None
    # True while the title is the provisional one and waits for the
    # automatic title (auto_title.py); renaming by hand or receiving the
    # title sets it to False. Chats without the field: False.
    title_auto: bool = False
    # Reasoning level chosen for this chat in the composer (low, medium or
    # high); None uses the model's default level. Chats without the field: None.
    reasoning_effort: str = None
    # Ids of the library packs (data/libs) this chat uses: detected from the
    # imports of every send and kept, so later snippets without imports still
    # keep the library names (turns._build_allowlist).
    library_packs: list = field(default_factory=list)
    # Library packs the user turned on by hand (the Libraries panel) and
    # the ones the user turned off, even if an import turns them on. The
    # active packs are (library_packs | packs_on) - packs_off (packs.py).
    packs_on: list = field(default_factory=list)
    packs_off: list = field(default_factory=list)
    # Tokens of the calls whose turns an edit dropped ({"input", "output"}):
    # what the chat spent beyond its current conversation. Chats without
    # the field: nothing discarded.
    discarded_tokens: dict = field(default_factory=dict)
    # Project and subproject the chat is organized in (projects.py ids);
    # None: no project / directly in the project. Local organization only:
    # never sent to the AI. Chats without the fields: None.
    project_id: str = None
    subproject_id: str = None

    @property
    def archived(self) -> bool:
        return self.status == STATUS_ARCHIVED
    def archive(self, at: str = None) -> None:
        """Archives the chat (read-only); at is the ISO moment."""
        self.status = STATUS_ARCHIVED
        self.archived_at = at or now_iso()

    def unarchive(self) -> None:
        """Back to active; whoever saves updates `updated`."""
        self.status = STATUS_ACTIVE
        self.archived_at = None

    def to_json(self) -> str:
        """Serializes the chat; lossless round trip. The reasoning
        override is written only when set."""
        data = {
            "version": CHAT_VERSION,
            "id": self.id,
            "title": self.title,
            "title_auto": bool(self.title_auto),
            "goal": self.goal,
            "status": self.status,
            "archived_at": self.archived_at,
            "terms": list(self.terms),
            "mapping": json.loads(self.mapping.to_json()),
            "blocks": [
                {
                    "block_id": block.block_id,
                    "filename_real": block.filename_real,
                    "label": block.label,
                    "file_alias": block.file_alias,
                    "is_new": block.is_new,
                    "deleted": block.deleted,
                    "variant": block.variant,
                    **({"source": block.source} if block.source else {}),
                    "versions": [
                        {
                            "n": version.n,
                            "origin": version.origin,
                            "obf_text": version.obf_text,
                            "turn": version.turn,
                        }
                        for version in block.versions
                    ],
                }
                for block in self.blocks
            ],
            "turns": [
                {
                    "n": turn.n,
                    "role": turn.role,
                    "text": turn.text,
                    "at": turn.at,
                    "meta": dict(turn.meta),
                }
                for turn in self.turns
            ],
            "resolved_new": list(self.resolved_new),
            "created": self.created,
            "updated": self.updated,
        }
        if self.reasoning_effort:
            data["reasoning_effort"] = self.reasoning_effort
        if self.library_packs:
            data["library_packs"] = sorted(self.library_packs)
        if self.packs_on:
            data["packs_on"] = sorted(self.packs_on)
        if self.packs_off:
            data["packs_off"] = sorted(self.packs_off)
        if self.discarded_tokens:
            data["discarded_tokens"] = dict(self.discarded_tokens)
        if self.project_id:
            data["project_id"] = self.project_id
            if self.subproject_id:
                data["subproject_id"] = self.subproject_id
        return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> "Chat":
        """Loads a chat; ChatError if the JSON or the map are broken."""
        try:
            data = json.loads(text)
        except ValueError as error:
            raise ChatError(ErrorCode.CHAT_CORRUPT_JSON, "corrupt chat: invalid JSON") from error
        if not isinstance(data, dict):
            raise ChatError(ErrorCode.CHAT_CORRUPT_JSON, "corrupt chat: invalid JSON")
        raw_map = data.get("mapping", {})
        try:
            data, _ = migrations.upgrade(migrations.CHAT, data)
            if isinstance(raw_map, dict):
                raw_map, _ = migrations.upgrade(migrations.MAP, raw_map)
        except migrations.MigrationError as error:
            raise ChatError(error.code, error.message, params=error.params) from error
        try:
            mapping = Mapping.from_json(json.dumps(raw_map))
        except (ValueError, TypeError, KeyError) as error:
            raise ChatError(ErrorCode.CHAT_CORRUPT_MAP, "corrupt chat: invalid map") from error
        blocks = []
        for item in data.get("blocks", []):
            versions = [
                BlockVersion(
                    n=int(version.get("n", 0)),
                    origin=str(version.get("origin", "human")),
                    obf_text=str(version.get("obf_text", "")),
                    turn=int(version.get("turn", 0)),
                )
                for version in item.get("versions", [])
            ]
            blocks.append(
                BlockRecord(
                    block_id=str(item.get("block_id", "")),
                    filename_real=str(item.get("filename_real", "")),
                    label=str(item.get("label", "")),
                    file_alias=str(item.get("file_alias", "")),
                    is_new=bool(item.get("is_new", False)),
                    deleted=bool(item.get("deleted", False)),
                    versions=versions,
                    variant=str(item.get("variant") or ""),
                    source=str(item.get("source") or ""),
                )
            )
        turns = [
            Turn(
                n=int(item.get("n", 0)),
                role=str(item.get("role", "message")),
                text=str(item.get("text", "")),
                at=str(item.get("at", "")),
                meta=dict(item.get("meta", {})),
            )
            for item in data.get("turns", [])
        ]
        updated = str(data.get("updated", now_iso()))
        status, archived_at = _read_status(data, updated)
        return cls(
            id=str(data.get("id", "")),
            title=str(data.get("title", "")),
            title_auto=data.get("title_auto") is True,
            goal=str(data.get("goal", "")),
            status=status,
            archived_at=archived_at,
            terms=[str(term) for term in data.get("terms", [])],
            mapping=mapping,
            blocks=blocks,
            turns=turns,
            resolved_new=[str(x) for x in data.get("resolved_new", [])],
            created=str(data.get("created", now_iso())),
            updated=updated,
            reasoning_effort=_read_reasoning(data.get("reasoning_effort")),
            library_packs=_read_packs(data.get("library_packs")),
            packs_on=_read_packs(data.get("packs_on")),
            packs_off=_read_packs(data.get("packs_off")),
            discarded_tokens=_read_discarded(data.get("discarded_tokens")),
            project_id=_read_ref(data.get("project_id")),
            subproject_id=_read_ref(data.get("subproject_id")) if _read_ref(data.get("project_id")) else None,
        )


def _read_discarded(value) -> dict:
    """discarded_tokens of a chat file: {"input", "output"} or {}."""
    if not isinstance(value, dict):
        return {}
    counts = {}
    for key in ("input", "output"):
        count = value.get(key)
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            return {}
        counts[key] = count
    return counts if any(counts.values()) else {}


def _read_packs(value) -> list:
    """Library pack ids of a chat file (unknown shapes are dropped)."""
    if not isinstance(value, list):
        return []
    return sorted({item for item in value if isinstance(item, str) and item})


def _read_ref(value):
    """A project or subproject id of a chat file; anything else is None."""
    return value if isinstance(value, str) and value else None


def _read_reasoning(value):
    """Reasoning override from the JSON; a broken value is no override."""
    try:
        return chat_reasoning(value)
    except ChatError:
        return None


def _read_status(data: dict, updated: str):
    """(status, archived_at) from the JSON.

    An archived chat without a date takes `updated`. An unknown status
    stays active.
    """
    status = str(data.get("status") or STATUS_ACTIVE)
    if status != STATUS_ARCHIVED:
        return STATUS_ACTIVE, None
    archived_at = data.get("archived_at")
    return STATUS_ARCHIVED, str(archived_at) if archived_at else updated


def _parse_time(text: str):
    """UTC datetime from TIME_FORMAT; ValueError if it cannot be parsed."""
    return datetime.strptime(str(text), TIME_FORMAT).replace(tzinfo=timezone.utc)


def validate_id(chat_id: str) -> str:
    """Validates the id format; ChatError if invalid."""
    if not isinstance(chat_id, str) or not re.fullmatch(CHAT_ID_RE, chat_id):
        raise ChatError(ErrorCode.INVALID_CHAT_ID, "invalid chat id")
    return chat_id


class ChatStore:
    """Saves one JSON per chat in home/chats."""

    def __init__(self, home):
        """home is CODEVEIL_HOME (path or Path)."""
        self.home = str(home)
        self.chats_dir = os.path.join(self.home, "chats")

    def _chat_path(self, chat_id: str) -> str:
        """Path of a chat JSON, with the id validated."""
        return os.path.join(self.chats_dir, validate_id(chat_id) + ".json")

    def create(self, title: str, goal: str, terms=()) -> Chat:
        """Creates a new chat (not saved); the id has a random suffix."""
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        chat_id = "%s-%s" % (stamp, uuid.uuid4().hex[:4])
        return Chat(
            id=chat_id,
            title=title or "",
            goal=goal or "",
            status=STATUS_ACTIVE,
            terms=[str(term) for term in (terms or [])],
            mapping=Mapping(),
        )

    def save(self, chat: Chat, touch: bool = True) -> None:
        """Saves the chat with an atomic write.

        touch=True marks activity (`updated`); maintenance saves with
        touch=False so as not to move the last activity.
        """
        if touch:
            chat.updated = now_iso()
        path = self._chat_path(chat.id)
        text = chat.to_json()
        os.makedirs(self.chats_dir, mode=0o700, exist_ok=True)
        with _file_lock(path):
            atomic_write_text(path, text, restricted=True)

    def load(self, chat_id: str) -> Chat:
        """Loads a chat by id; ChatError if it does not exist or is broken.

        The read is serialized with the saves and deletes of the same chat
        (_file_lock), so it always sees a whole file and never holds it
        open while it is replaced or deleted."""
        path = self._chat_path(chat_id)

        def read():
            with open(path, "r", encoding="utf-8") as handle:
                return handle.read()

        try:
            with _file_lock(path):
                text = retry_sharing(read)
        except OSError as error:
            raise ChatError(ErrorCode.CHAT_NOT_FOUND, "chat does not exist") from error
        chat = Chat.from_json(text)
        if chat.id != chat_id:
            raise ChatError(ErrorCode.CHAT_CORRUPT, "corrupt chat")
        return chat

    def list(self) -> list:
        """Summary list: no code, no map and no names."""
        items = []
        for chat in self._iter_chats():
            items.append(
                {
                    "id": chat.id,
                    "title": chat.title,
                    "title_auto": bool(chat.title_auto),
                    "status": chat.status,
                    "archived_at": chat.archived_at,
                    "updated": chat.updated,
                    "n_turns": len(chat.turns),
                    "n_blocks": len(chat.blocks),
                    "project_id": chat.project_id,
                    "subproject_id": chat.subproject_id,
                }
            )
        return items

    def delete(self, chat_id: str) -> None:
        """Deletes the chat JSON; ChatError if it does not exist.

        Serialized with the reads and saves of the same chat; a removal
        refused by another process holding the file is retried."""
        path = self._chat_path(chat_id)
        with _file_lock(path):
            if not os.path.isfile(path):
                raise ChatError(ErrorCode.CHAT_NOT_FOUND, "chat does not exist")
            try:
                retry_sharing(lambda: os.remove(path))
            except FileNotFoundError as error:
                raise ChatError(ErrorCode.CHAT_NOT_FOUND, "chat does not exist") from error

    def _iter_chats(self):
        """Loadable chats of the folder. Broken ones, and those deleted
        between the folder listing and their read, are skipped."""
        if not os.path.isdir(self.chats_dir):
            return
        for name in sorted(os.listdir(self.chats_dir)):
            if not name.endswith(".json"):
                continue
            try:
                yield self.load(validate_id(name[: -len(".json")]))
            except ChatError:
                continue

    def maintain(self, archive_days: int, delete_days: int, now=None,
                 chat_lock=None, project_ids=None) -> dict:
        """Maintenance: archives the active chats without activity
        (`updated`) for more than archive_days and deletes those archived
        for more than delete_days. now: UTC datetime (tests).
        Returns {"archived": [ids], "deleted": [ids]}.

        chat_lock(chat_id) -> threading.Lock: the per-chat lock of the
        service (send, automatic title, chat actions). With it, each chat
        is decided and written under its lock, re-read once the lock is
        held, so a send or a title saved meanwhile is neither overwritten
        nor deleted. A chat whose lock is taken is skipped without waiting
        (it is busy, so it is active): the next run looks at it again.

        project_ids: ids of the projects that exist. An archived chat in one
        of them is never deleted (it was organized on purpose); it is still
        archived like any other chat."""
        kept = set(project_ids or ())
        now = now or datetime.now(timezone.utc)
        archive_limit = now - timedelta(days=archive_days)
        delete_limit = now - timedelta(days=delete_days)
        result = {"archived": [], "deleted": []}
        for chat in list(self._iter_chats()):
            lock = chat_lock(chat.id) if chat_lock is not None else None
            if lock is not None and not lock.acquire(blocking=False):
                continue
            try:
                if lock is not None:
                    chat = self.load(chat.id)
                if chat.archived:
                    if chat.project_id in kept:
                        continue
                    if _parse_time(chat.archived_at) < delete_limit:
                        self.delete(chat.id)
                        result["deleted"].append(chat.id)
                elif _parse_time(chat.updated) < archive_limit:
                    chat.archive(now.strftime(TIME_FORMAT))
                    self.save(chat, touch=False)
                    result["archived"].append(chat.id)
            except (ChatError, ValueError, OSError):
                continue
            finally:
                if lock is not None:
                    lock.release()
        return result


def _is_inside(path: str, folder: str) -> bool:
    """True if path is inside folder or is the same folder."""
    try:
        common = os.path.commonpath([path, folder])
    except ValueError:
        return False
    return common == folder


def _inside_repo(path: str) -> bool:
    """True if the path or any ancestor contains a .git directory."""
    current = os.path.abspath(path)
    while True:
        if os.path.isdir(os.path.join(current, ".git")):
            return True
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent


def _temp_dir() -> str:
    """The system Temp folder (a function so tests can move it)."""
    return tempfile.gettempdir()


def _inside_temp(path: str) -> bool:
    """True if the path is the system Temp folder or inside it (symlinks
    and letter case resolved, so /tmp matches /private/tmp)."""
    def normal(value):
        return os.path.normcase(os.path.realpath(value))

    return _is_inside(normal(path), normal(_temp_dir()))


def check_paths(home, ai_root=None, allow_temp: bool = False) -> None:
    """Validates the location of CODEVEIL_HOME and creates it if missing.

    Rejects with ChatError: CODEVEIL_HOME equal to the system root,
    inside ai_root (if defined), inside a folder with .git or inside the
    system Temp folder (allow_temp=True skips this last check, for the
    throwaway home of --self-test). A home that does not exist yet is then
    created readable only by the current user (an existing one is never
    changed; codeveil.home_perms.loose_permissions tells if it is loose).
    """
    home_path = os.path.abspath(os.path.expanduser(str(home)))
    if home_path == os.path.abspath(os.sep):
        raise ChatError(ErrorCode.PATHS_HOME_IS_ROOT, "CODEVEIL_HOME cannot be the system root")
    if ai_root:
        ai_path = os.path.abspath(os.path.expanduser(str(ai_root)))
        if _is_inside(home_path, ai_path):
            raise ChatError(ErrorCode.PATHS_HOME_INSIDE_AI_ROOT, "CODEVEIL_HOME cannot be inside ai_root")
    if _inside_repo(home_path):
        raise ChatError(
            ErrorCode.PATHS_INSIDE_GIT_REPO,
            "CODEVEIL_HOME cannot be inside a repository with .git",
        )
    if not allow_temp and _inside_temp(home_path):
        raise ChatError(
            ErrorCode.PATHS_HOME_IN_TEMP,
            "CODEVEIL_HOME cannot be inside the system Temp folder",
        )
    ensure_home(home_path)
