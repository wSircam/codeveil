"""Schema versions of the files in CODEVEIL_HOME and their migrations.

Every JSON file codeveil writes carries the version of its format:

- config.json: "schema_version" (a hand-edited file may lack it: version 1).
- keys.json (providers/keystore.py): "version".
- chats/<id>.json (chat/chats.py): "version", and the chat map inside it
  (core/mapping.py) its own "version".

A format is a Format: its name, the key that holds the version, the
current version and one step per older version. A step is a pure function
dict -> dict that turns version N into N + 1; upgrade() applies them in
order and stamps the new version. Adding a step is the only change needed
when a format becomes incompatible: bump `current` and register the step
under the old version.

A file written by a NEWER codeveil (version above `current`) is never
rewritten or downgraded: FormatTooNew is raised and the front end tells
the human to update the app.

config.json and keys.json are migrated on disk at startup
(migrate_home), after a copy of the old file is saved in
CODEVEIL_HOME/backups/. Chats are migrated in memory when they are
loaded and written in the current version the next time they are saved.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import dataclass, field

from .errors import AppError, ErrorCode

BACKUP_DIR = "backups"


class MigrationError(AppError):
    """A file could not be migrated (it is left as it was)."""


class FormatTooNew(MigrationError):
    """The file was written by a newer codeveil than this one."""


@dataclass(frozen=True)
class Format:
    """A versioned file format."""

    name: str
    # Key of the JSON object that holds the version.
    key: str
    # Version this codeveil writes.
    current: int
    # {old version: step}; the step turns that version into the next one.
    steps: dict = field(default_factory=dict)


def _chat_1_to_2(data: dict) -> dict:
    """Chat 1 -> 2: library packs became per chat (libraries.py). A chat
    of version 1 kept the names of every library, so it gets every built-in
    pack: its aliases stay consistent with what the AI already saw."""
    from . import libraries

    data["library_packs"] = sorted(pack.id for pack in libraries.builtin_packs())
    return data


# Chats written before the code was translated to English (still version
# 2) keep Spanish roles and meta keys. Unknown keys pass through.
_LEGACY_ROLES = {"mensaje": "message", "respuesta": "response"}  # allow-spanish
_LEGACY_META = {
    "nuevos": "new", "actualizados": "updated", "sin_cambios": "unchanged",
    "enviados": "sent", "proveedor": "provider", "modelo": "model",  # allow-spanish
    "revision": "review", "resumen": "summary", "tokens_titulo": "tokens_title",
}
_LEGACY_TOKENS = {"entrada": "input", "salida": "output"}
_LEGACY_KEPT = {"corto": "short", "acceso_vistas": "view_access"}
_LEGACY_ORIGINS = {"humano": "human"}


def _renamed(values: dict, names: dict) -> dict:
    """values with the legacy keys renamed; a key already present under its
    new name wins over the legacy one."""
    result = {}
    for key, value in values.items():
        new = names.get(key, key)
        if new in result and new != key:
            continue
        result[new] = value
    return result


def _chat_2_to_3(data: dict) -> dict:
    """Chat 2 -> 3: legacy Spanish roles, meta keys,
    token keys, kept categories and version origins become the English
    names the code reads. Without this the history left those turns out
    (or sent a legacy message as an assistant turn) and the chat view hid
    them."""
    turns = []
    for turn in data.get("turns") or []:
        if not isinstance(turn, dict):
            turns.append(turn)
            continue
        turn = dict(turn)
        role = turn.get("role")
        turn["role"] = _LEGACY_ROLES.get(role, role)
        meta = turn.get("meta")
        if isinstance(meta, dict):
            meta = _renamed(meta, _LEGACY_META)
            for key in ("tokens", "tokens_title"):
                if isinstance(meta.get(key), dict):
                    meta[key] = _renamed(meta[key], _LEGACY_TOKENS)
            review = meta.get("review")
            if isinstance(review, dict) and isinstance(review.get("kept"), dict):
                meta["review"] = dict(review, kept=_renamed(review["kept"], _LEGACY_KEPT))
            turn["meta"] = meta
        turns.append(turn)
    data["turns"] = turns
    blocks = []
    for block in data.get("blocks") or []:
        if isinstance(block, dict) and isinstance(block.get("versions"), list):
            block = dict(block, versions=[
                dict(v, origin=_LEGACY_ORIGINS.get(v.get("origin"), v.get("origin")))
                if isinstance(v, dict) and "origin" in v else v
                for v in block["versions"]])
        blocks.append(block)
    data["blocks"] = blocks
    return data


# Formats of CODEVEIL_HOME.
CONFIG = Format("config.json", "schema_version", 1)
KEYS_INDEX = Format("keys.json", "version", 1)
CHAT = Format("chat", "version", 3, {1: _chat_1_to_2, 2: _chat_2_to_3})
MAP = Format("chat map", "version", 1)
FORMATS = (CONFIG, KEYS_INDEX, CHAT, MAP)


def version_of(fmt: Format, data: dict) -> int:
    """Version of a loaded file; a missing version is 1 (files written
    before versions were read, or a hand-edited config.json)."""
    value = data.get(fmt.key, 1)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise MigrationError(
            ErrorCode.FORMAT_INVALID_VERSION,
            "%s has an invalid version" % fmt.name,
            params={"file": fmt.name},
        )
    return value


def check_supported(fmt: Format, data: dict) -> int:
    """Version of the file; FormatTooNew if this codeveil cannot read it."""
    version = version_of(fmt, data)
    if version > fmt.current:
        raise FormatTooNew(
            ErrorCode.FORMAT_TOO_NEW,
            "%s was written by a newer version of codeveil" % fmt.name,
            params={"file": fmt.name},
        )
    return version


def upgrade(fmt: Format, data: dict):
    """(data in the current version, True if any step ran).

    The input dict is not modified. Raises FormatTooNew for a newer file
    and MigrationError when a step is missing or fails.
    """
    version = check_supported(fmt, data)
    if version == fmt.current:
        return data, False
    result = dict(data)
    while version < fmt.current:
        step = fmt.steps.get(version)
        if step is None:
            raise MigrationError(
                ErrorCode.MIGRATION_FAILED,
                "no migration of %s from version %d" % (fmt.name, version),
                params={"file": fmt.name},
            )
        try:
            result = step(dict(result))
        except Exception as error:  # noqa: BLE001 - reported as a migration error
            raise MigrationError(
                ErrorCode.MIGRATION_FAILED,
                "the migration of %s from version %d failed" % (fmt.name, version),
                params={"file": fmt.name},
            ) from error
        if not isinstance(result, dict):
            raise MigrationError(
                ErrorCode.MIGRATION_FAILED,
                "the migration of %s from version %d failed" % (fmt.name, version),
                params={"file": fmt.name},
            )
        version += 1
        result[fmt.key] = version
    return result, True


def backup_path(home, filename: str, version: int) -> str:
    """CODEVEIL_HOME/backups/<file>.v<version>.<UTC timestamp>."""
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    return os.path.join(str(home), BACKUP_DIR, "%s.v%d.%s" % (filename, version, stamp))


def migrate_file(home, filename: str, fmt: Format, write) -> bool:
    """Migrates CODEVEIL_HOME/<filename> on disk; True if it was rewritten.

    A missing, unreadable or malformed file is left alone (its own loader
    handles that case). Before rewriting, the old file is copied to
    backups/; `write(path, data)` writes the new content atomically.
    """
    path = os.path.join(str(home), filename)
    if not os.path.isfile(path):
        return False
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict):
        return False
    old_version = version_of(fmt, data)
    new_data, changed = upgrade(fmt, data)
    if not changed:
        return False
    backup = backup_path(home, filename, old_version)
    os.makedirs(os.path.dirname(backup), mode=0o700, exist_ok=True)
    shutil.copy2(path, backup)
    write(path, new_data)
    return True


def _write_json(path: str, data: dict) -> None:
    from .chat.chats import atomic_write_text

    text = json.dumps(data, ensure_ascii=True, indent=2) + "\n"
    atomic_write_text(path, text, restricted=True)


def migrate_home(home) -> list:
    """Migrates config.json and keys.json of CODEVEIL_HOME at startup.

    Returns the names of the files that were rewritten. Raises
    FormatTooNew when either was written by a newer codeveil.
    """
    from .configuration.settings import write_config

    migrated = []
    if migrate_file(home, "config.json", CONFIG, lambda _path, data: write_config(home, data)):
        migrated.append("config.json")
    if migrate_file(home, "keys.json", KEYS_INDEX, _write_json):
        migrated.append("keys.json")
    return migrated
