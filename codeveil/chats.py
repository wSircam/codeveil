"""Chats: data model, storage and path validation.

A Chat holds its alias map, its turn history and its block ledger. The
real texts of the human (goal and messages) are stored as real text in
the chat JSON, which lives only in CODEVEIL_HOME; code is stored only
obfuscated in the block versions. ChatStore saves one JSON per chat in
home/chats with an atomic write and 0o600 permissions when the system
allows it.

check_paths validates the folder layout at startup and rejects the
dangerous combinations with ChatError; warning-only cases are returned
as a list of messages.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .errors import AppError, ErrorCode
from .mapping import Mapping

CHAT_ID_RE = r"^\d{8}-\d{6}-[0-9a-f]{4}$"
CHAT_VERSION = 1
MARKER_NAME = ".codeveil-chat"
TIME_FORMAT = "%Y-%m-%dT%H:%M:%S"
MAX_VERSIONS = 5

MODES = ("folder", "api")
# Only two states: active or archived (read-only).
STATUS_ACTIVE = "active"
STATUS_ARCHIVED = "archived"
ARCHIVED_MESSAGE = "chat archived: unarchive it to continue"


def archived_error():
    """The ChatError raised when writing to an archived chat."""
    return ChatError(ErrorCode.CHAT_ARCHIVED, ARCHIVED_MESSAGE)
# Provisional title of a new chat until the automatic one arrives.
NEW_CHAT_TITLE = "New chat"


class ChatError(AppError):
    """Error of chats and folder mode.

    Messages never include code or real names.
    """


def now_iso() -> str:
    """Current moment in ISO 8601 UTC."""
    return datetime.now(timezone.utc).strftime(TIME_FORMAT)


def normalize_text(text: str) -> str:
    """Normalizes line breaks and removes the trailing ones."""
    return (text or "").replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")


def atomic_write_text(path: str, text: str, restricted: bool = False) -> None:
    """Atomic UTF-8 write.

    The temporary file is created in the SAME folder as the destination
    and replaced with os.replace. With restricted=True chmod 0o600 is
    requested for the temporary file (the system may ignore it).
    """
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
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
        os.replace(handle.name, path)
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
    mode: str
    status: str
    terms: list
    mapping: "Mapping"
    blocks: list = field(default_factory=list)
    turns: list = field(default_factory=list)
    pending_requests: list = field(default_factory=list)
    resolved_new: list = field(default_factory=list)
    control_hashes: dict = field(default_factory=dict)
    workspace_path: str = None
    created: str = field(default_factory=now_iso)
    updated: str = field(default_factory=now_iso)
    unexpected: list = field(default_factory=list)
    # Language profile (languages/profiles.py): set when the chat is
    # created and never changes. A chat without the field is "android".
    profile: str = "android"
    # Moment it was archived (ISO UTC) or None if it is active.
    archived_at: str = None
    # True while the title is the provisional one and waits for the
    # automatic title (auto_title.py); renaming by hand or receiving the
    # title sets it to False. Chats without the field: False.
    title_auto: bool = False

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
        """Serializes the chat; lossless round trip."""
        return json.dumps(
            {
                "version": CHAT_VERSION,
                "id": self.id,
                "title": self.title,
                "title_auto": bool(self.title_auto),
                "goal": self.goal,
                "mode": self.mode,
                "profile": self.profile,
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
                "pending_requests": list(self.pending_requests),
                "resolved_new": list(self.resolved_new),
                "control_hashes": dict(self.control_hashes),
                "workspace_path": self.workspace_path,
                "created": self.created,
                "updated": self.updated,
                "unexpected": list(self.unexpected),
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )

    @classmethod
    def from_json(cls, text: str) -> "Chat":
        """Loads a chat; ChatError if the JSON or the map are broken."""
        try:
            data = json.loads(text)
        except ValueError as error:
            raise ChatError(ErrorCode.CHAT_CORRUPT_JSON, "corrupt chat: invalid JSON") from error
        if not isinstance(data, dict):
            raise ChatError(ErrorCode.CHAT_CORRUPT_JSON, "corrupt chat: invalid JSON")
        try:
            mapping = Mapping.from_json(json.dumps(data.get("mapping", {})))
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
        workspace = data.get("workspace_path")
        updated = str(data.get("updated", now_iso()))
        status, archived_at = _read_status(data, updated)
        return cls(
            id=str(data.get("id", "")),
            title=str(data.get("title", "")),
            title_auto=data.get("title_auto") is True,
            goal=str(data.get("goal", "")),
            mode=str(data.get("mode", "folder")),
            profile=str(data.get("profile") or "android"),
            status=status,
            archived_at=archived_at,
            terms=[str(term) for term in data.get("terms", [])],
            mapping=mapping,
            blocks=blocks,
            turns=turns,
            pending_requests=[str(x) for x in data.get("pending_requests", [])],
            resolved_new=[str(x) for x in data.get("resolved_new", [])],
            control_hashes=dict(data.get("control_hashes", {})),
            workspace_path=str(workspace) if workspace else None,
            created=str(data.get("created", now_iso())),
            updated=updated,
            unexpected=[str(x) for x in data.get("unexpected", [])],
        )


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
    if not isinstance(chat_id, str) or not re.match(CHAT_ID_RE, chat_id):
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

    def create(self, title: str, goal: str, mode: str, terms=(), profile=None) -> Chat:
        """Creates a new chat (not saved); the id has a random suffix.

        profile: id in the profile registry (None: the default); an
        unknown one is a ChatError.
        """
        from .languages import profiles

        if mode not in MODES:
            raise ChatError(ErrorCode.INVALID_CHAT_MODE, "invalid chat mode")
        chosen = profiles.default() if profile is None else profiles.by_id(profile)
        if chosen is None:
            raise ChatError(ErrorCode.INVALID_CHAT_PROFILE, "invalid chat profile")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        chat_id = "%s-%s" % (stamp, uuid.uuid4().hex[:4])
        return Chat(
            id=chat_id,
            title=title or "",
            goal=goal or "",
            mode=mode,
            status=STATUS_ACTIVE,
            terms=[str(term) for term in (terms or [])],
            mapping=Mapping(),
            profile=chosen.id,
        )

    def save(self, chat: Chat, touch: bool = True) -> None:
        """Saves the chat with an atomic write.

        touch=True marks activity (`updated`); maintenance saves with
        touch=False so as not to move the last activity.
        """
        if touch:
            chat.updated = now_iso()
        os.makedirs(self.chats_dir, exist_ok=True)
        atomic_write_text(self._chat_path(chat.id), chat.to_json(), restricted=True)

    def load(self, chat_id: str) -> Chat:
        """Loads a chat by id; ChatError if it does not exist or is broken."""
        path = self._chat_path(chat_id)
        try:
            with open(path, "r", encoding="utf-8") as handle:
                text = handle.read()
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
                    "mode": chat.mode,
                    "profile": chat.profile,
                    "status": chat.status,
                    "archived_at": chat.archived_at,
                    "updated": chat.updated,
                    "n_turns": len(chat.turns),
                    "n_blocks": len(chat.blocks),
                }
            )
        return items

    def delete(self, chat_id: str) -> list:
        """Deletes the JSON and the work folder.

        The folder is only deleted if it contains the marker with the
        same id; otherwise it is kept and a warning is given. Returns the
        warnings.
        """
        path = self._chat_path(chat_id)
        if not os.path.isfile(path):
            raise ChatError(ErrorCode.CHAT_NOT_FOUND, "chat does not exist")
        try:
            with open(path, "r", encoding="utf-8") as handle:
                chat = Chat.from_json(handle.read())
        except (OSError, ChatError):
            chat = None
        os.remove(path)
        warnings = []
        if chat is not None and chat.workspace_path:
            warnings.extend(self._delete_workspace(str(chat_id), chat.workspace_path))
        return warnings

    def _delete_workspace(self, chat_id: str, workspace_path: str) -> list:
        """Deletes the folder only if the marker carries the same id."""
        marker_id = None
        try:
            with open(os.path.join(workspace_path, MARKER_NAME), "r",
                      encoding="utf-8") as handle:
                marker_id = handle.read().strip()
        except OSError:
            pass
        if marker_id == chat_id:
            shutil.rmtree(workspace_path, ignore_errors=True)
            return []
        return [
            "warning: the work folder does not have this chat marker;"
            " it was not deleted"
        ]

    def _iter_chats(self):
        """Loadable chats of the folder (broken ones are skipped)."""
        if not os.path.isdir(self.chats_dir):
            return
        for name in sorted(os.listdir(self.chats_dir)):
            if not name.endswith(".json"):
                continue
            try:
                yield self.load(validate_id(name[: -len(".json")]))
            except ChatError:
                continue

    def maintain(self, archive_days: int, delete_days: int, now=None) -> dict:
        """Maintenance: archives the active chats without activity
        (`updated`) for more than archive_days and deletes (with delete,
        which respects the folder marker) those archived for more than
        delete_days. now: UTC datetime (tests).
        Returns {"archived": [ids], "deleted": [ids]}."""
        now = now or datetime.now(timezone.utc)
        archive_limit = now - timedelta(days=archive_days)
        delete_limit = now - timedelta(days=delete_days)
        result = {"archived": [], "deleted": []}
        for chat in list(self._iter_chats()):
            try:
                if chat.archived:
                    if _parse_time(chat.archived_at) < delete_limit:
                        self.delete(chat.id)
                        result["deleted"].append(chat.id)
                elif _parse_time(chat.updated) < archive_limit:
                    chat.archive(now.strftime(TIME_FORMAT))
                    self.save(chat, touch=False)
                    result["archived"].append(chat.id)
            except (ChatError, ValueError, OSError):
                continue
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


def check_paths(home, workspace_root, ai_root=None) -> list:
    """Validates the folder layout.

    Rejects with ChatError: workspace_root inside CODEVEIL_HOME or the
    other way around, workspace_root equal to the home directory or to
    the system root, CODEVEIL_HOME inside ai_root (if defined) and
    either of them inside a folder with .git. Warning-only cases
    (workspace_root outside ai_root) are returned.
    """
    warnings = []
    home_path = os.path.abspath(os.path.expanduser(str(home)))
    workspace = os.path.abspath(os.path.expanduser(str(workspace_root)))
    if _is_inside(workspace, home_path) or _is_inside(home_path, workspace):
        raise ChatError(
            ErrorCode.PATHS_NESTED,
            "the work folder and CODEVEIL_HOME cannot be nested",
        )
    personal = os.path.abspath(os.path.expanduser("~"))
    if workspace == personal or workspace == os.path.abspath(os.sep):
        raise ChatError(
            ErrorCode.PATHS_WORKSPACE_IS_HOME,
            "the work folder cannot be the home directory"
            " or the system root",
        )
    if home_path == os.path.abspath(os.sep):
        raise ChatError(ErrorCode.PATHS_HOME_IS_ROOT, "CODEVEIL_HOME cannot be the system root")
    if ai_root:
        ai_path = os.path.abspath(os.path.expanduser(str(ai_root)))
        if _is_inside(home_path, ai_path):
            raise ChatError(ErrorCode.PATHS_HOME_INSIDE_AI_ROOT, "CODEVEIL_HOME cannot be inside ai_root")
        if not _is_inside(workspace, ai_path):
            warnings.append("warning: the work folder is outside ai_root")
    for path in (workspace, home_path):
        if _inside_repo(path):
            raise ChatError(
                ErrorCode.PATHS_INSIDE_GIT_REPO,
                "the folders cannot be inside a repository"
                " with .git",
            )
    return warnings
