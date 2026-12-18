"""Projects and subprojects: local organization of the chats.

Two fixed levels: a project holds subprojects, and a chat points at a
project and optionally at one of its subprojects (Chat.project_id,
Chat.subproject_id). Every project and subproject lives in one file,
CODEVEIL_HOME/projects.json, written atomically with the same per-file
lock and Windows retry as the chat files.

Names are the user's own data: they never travel to the AI provider.
Deleting a project or subproject never touches a chat file: a chat that
points at an id that no longer exists is read as "no project" (or as
directly in its project), see ProjectStore.resolve.

Each project and subproject has a `settings` object, empty for now and
kept as it is on every write: the place for settings shared by the chats
of a project (library packs on and off, sensitive terms).
"""

from __future__ import annotations

import json
import os
import threading
import uuid

from .. import migrations
from ..errors import AppError, ErrorCode
from .chats import _file_lock, atomic_write_text, now_iso, retry_sharing

PROJECTS_FILE = "projects.json"
PROJECTS_VERSION = migrations.PROJECTS.current
NAME_MAX = 60

# One change lock per projects file, shared by every ProjectStore of the
# process: a read-modify-write never loses another one.
_CHANGE_LOCKS = {}
_CHANGE_LOCKS_GUARD = threading.Lock()

_PROJECT_ID_PREFIX = "p_"
_SUBPROJECT_ID_PREFIX = "s_"


class ProjectError(AppError):
    """Error of projects and subprojects (names never in the message)."""


def _not_found(kind: str) -> ProjectError:
    code = ErrorCode.PROJECT_NOT_FOUND if kind == "project" else ErrorCode.SUBPROJECT_NOT_FOUND
    return ProjectError(code, "%s does not exist" % kind, status=404)


def clean_name(value) -> str:
    """A project or subproject name: trimmed, 1 to NAME_MAX characters,
    on one line. Anything else is PROJECT_NAME_INVALID."""
    name = " ".join(str(value or "").split())
    if not name or len(name) > NAME_MAX:
        raise ProjectError(ErrorCode.PROJECT_NAME_INVALID, "invalid project name",
                           params={"max": NAME_MAX})
    return name


def _new_id(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:10]


def _entry(item, prefix: str):
    """A project or subproject read from the file, or None if broken."""
    if not isinstance(item, dict):
        return None
    entry_id = item.get("id")
    name = item.get("name")
    if not isinstance(entry_id, str) or not entry_id.startswith(prefix):
        return None
    if not isinstance(name, str) or not name.strip():
        return None
    settings = item.get("settings")
    return {
        "id": entry_id,
        "name": name,
        "created": str(item.get("created") or now_iso()),
        "updated": str(item.get("updated") or now_iso()),
        "settings": dict(settings) if isinstance(settings, dict) else {},
    }


def _read_projects(data) -> list:
    projects = []
    seen = set()
    for item in data.get("projects", []) if isinstance(data, dict) else []:
        project = _entry(item, _PROJECT_ID_PREFIX)
        if project is None or project["id"] in seen:
            continue
        seen.add(project["id"])
        subprojects = []
        for sub in item.get("subprojects", []) or []:
            entry = _entry(sub, _SUBPROJECT_ID_PREFIX)
            if entry is None or entry["id"] in seen:
                continue
            seen.add(entry["id"])
            subprojects.append(entry)
        project["subprojects"] = subprojects
        projects.append(project)
    return projects


def _taken(entries, name: str, skip_id: str = None) -> bool:
    folded = name.casefold()
    return any(e["name"].casefold() == folded and e["id"] != skip_id for e in entries)


def _name_taken() -> ProjectError:
    return ProjectError(ErrorCode.PROJECT_NAME_TAKEN, "name already used at this level",
                        status=409)


class ProjectStore:
    """Reads and writes CODEVEIL_HOME/projects.json.

    Every change is a read-modify-write under one lock of the process, so
    two changes never lose each other. A missing file is an empty list; a
    broken one is PROJECTS_CORRUPT (it is never overwritten by a change)."""

    def __init__(self, home):
        self.home = str(home)
        self.path = os.path.join(self.home, PROJECTS_FILE)
        key = os.path.normcase(os.path.abspath(self.path))
        with _CHANGE_LOCKS_GUARD:
            self._lock = _CHANGE_LOCKS.setdefault(key, threading.Lock())

    # -- reading -----------------------------------------------------------
    def _read(self) -> list:
        def read():
            with open(self.path, "r", encoding="utf-8") as handle:
                return handle.read()

        with _file_lock(self.path):
            if not os.path.isfile(self.path):
                return []
            try:
                text = retry_sharing(read)
                data = json.loads(text)
                data, _ = migrations.upgrade(migrations.PROJECTS, data)
            except migrations.MigrationError as error:
                raise ProjectError(error.code, error.message, params=error.params,
                                   status=500) from error
            except (OSError, ValueError) as error:
                raise ProjectError(ErrorCode.PROJECTS_CORRUPT, "projects file is broken",
                                   status=500) from error
        return _read_projects(data)

    def _write(self, projects: list) -> None:
        data = {"version": PROJECTS_VERSION, "projects": projects}
        text = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)
        with _file_lock(self.path):
            atomic_write_text(self.path, text, restricted=True)

    def list(self) -> list:
        """Every project with its subprojects, in creation order."""
        return self._read()

    def ids(self) -> dict:
        """{project id: set of its subproject ids}."""
        return {p["id"]: {s["id"] for s in p["subprojects"]} for p in self._read()}

    def resolve(self, project_id, subproject_id, ids: dict = None):
        """(project_id, subproject_id) as they really stand: an id that no
        longer exists falls back to no project, or to directly in the
        project for a subproject that was deleted or is not its own."""
        ids = self.ids() if ids is None else ids
        if not project_id or project_id not in ids:
            return None, None
        if subproject_id and subproject_id in ids[project_id]:
            return project_id, subproject_id
        return project_id, None

    # -- changes -----------------------------------------------------------
    def _change(self, change):
        with self._lock:
            projects = self._read()
            result = change(projects)
            self._write(projects)
            return result

    def create_project(self, name) -> dict:
        name = clean_name(name)

        def change(projects):
            if _taken(projects, name):
                raise _name_taken()
            stamp = now_iso()
            project = {"id": _new_id(_PROJECT_ID_PREFIX), "name": name, "created": stamp,
                       "updated": stamp, "settings": {}, "subprojects": []}
            projects.append(project)
            return project

        return self._change(change)

    def rename_project(self, project_id, name) -> dict:
        name = clean_name(name)

        def change(projects):
            project = _find(projects, project_id)
            if _taken(projects, name, skip_id=project_id):
                raise _name_taken()
            project["name"] = name
            project["updated"] = now_iso()
            return project

        return self._change(change)

    def delete_project(self, project_id) -> None:
        def change(projects):
            projects.remove(_find(projects, project_id))

        self._change(change)

    def create_subproject(self, project_id, name) -> dict:
        name = clean_name(name)

        def change(projects):
            project = _find(projects, project_id)
            if _taken(project["subprojects"], name):
                raise _name_taken()
            stamp = now_iso()
            sub = {"id": _new_id(_SUBPROJECT_ID_PREFIX), "name": name, "created": stamp,
                   "updated": stamp, "settings": {}}
            project["subprojects"].append(sub)
            project["updated"] = stamp
            return sub

        return self._change(change)

    def rename_subproject(self, subproject_id, name) -> dict:
        name = clean_name(name)

        def change(projects):
            project, sub = _find_sub(projects, subproject_id)
            if _taken(project["subprojects"], name, skip_id=subproject_id):
                raise _name_taken()
            sub["name"] = name
            sub["updated"] = now_iso()
            return sub

        return self._change(change)

    def delete_subproject(self, subproject_id) -> str:
        """Deletes a subproject; returns the id of its project."""
        def change(projects):
            project, sub = _find_sub(projects, subproject_id)
            project["subprojects"].remove(sub)
            project["updated"] = now_iso()
            return project["id"]

        return self._change(change)


def _find(projects, project_id) -> dict:
    for project in projects:
        if project["id"] == project_id:
            return project
    raise _not_found("project")


def _find_sub(projects, subproject_id):
    for project in projects:
        for sub in project["subprojects"]:
            if sub["id"] == subproject_id:
                return project, sub
    raise _not_found("subproject")
