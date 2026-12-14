"""Projects view rules: the tree of the side menu, breadcrumbs and the
targets of "Move to...".

Pure rules. `projects` are ProjectView dicts of the service (id, name,
subprojects: [{id, name}]) and `chats` are ChatListItem dicts (id, title,
status, updated, archived_at, project_id, subproject_id). Names are the
user's own text and are shown as they are.
"""

from __future__ import annotations

from .menu import is_archived, sort_active, sort_archived

SEPARATOR = " \u203a "


def _by_name(items) -> list:
    return sorted(items, key=lambda item: (item.get("name") or "").casefold())


def project_names(projects) -> dict:
    """{project id: name} and {subproject id: name} in one map."""
    names = {}
    for project in projects or []:
        names[project["id"]] = project.get("name") or ""
        for sub in project.get("subprojects") or []:
            names[sub["id"]] = sub.get("name") or ""
    return names


def breadcrumb(project_id, subproject_id, projects=None, names=None) -> str:
    """"Project > Subproject", "Project", or "" for a chat without a project
    (or one whose project is unknown)."""
    names = project_names(projects) if names is None else names
    if not project_id or project_id not in names:
        return ""
    parts = [names[project_id]]
    if subproject_id and subproject_id in names:
        parts.append(names[subproject_id])
    return SEPARATOR.join(parts)


def move_targets(projects) -> list:
    """Places a chat can move to, in tree order: "no project" first, then each
    project followed by its subprojects. [{projectId, subprojectId, name,
    depth}] ("" for none)."""
    targets = [{"projectId": "", "subprojectId": "", "name": "", "depth": 0}]
    for project in _by_name(projects or []):
        targets.append({"projectId": project["id"], "subprojectId": "",
                        "name": project.get("name") or "", "depth": 0})
        for sub in _by_name(project.get("subprojects") or []):
            targets.append({"projectId": project["id"], "subprojectId": sub["id"],
                            "name": sub.get("name") or "", "depth": 1})
    return targets


def chats_in(chats, project_id, subproject_id=None, whole_project=False) -> list:
    """Chats placed in a project (whole_project: also in its subprojects) or
    in one of its subprojects."""
    found = []
    for chat in chats or []:
        if chat.get("project_id") != project_id:
            continue
        if whole_project or (chat.get("subproject_id") or None) == (subproject_id or None):
            found.append(chat)
    return found


def archived_key(container_id: str) -> str:
    """Expanded-state key of the "Archived" group of a project or subproject."""
    return container_id + ":archived"


def build_tree(projects, chats, expanded) -> list:
    """Visible rows of the Projects view, in order (a flat list for a
    Repeater). `expanded` is {node id: bool}; everything starts collapsed.

    Rows: {kind: "project" | "subproject" | "archived" | "chat", id, depth,
    expanded, count, projectId, subprojectId, name} for the containers and the
    "Archived (N)" groups; a "chat" row carries the chat dict in `chat`.
    Inside a project: its subprojects (by name), then the chats placed
    directly in it, then its archived chats. `count` is the number of active
    chats of the container (subprojects included for a project)."""
    expanded = expanded or {}
    chats = list(chats or [])
    rows = []

    def add_chats(depth, project_id, subproject_id, container_id):
        placed = chats_in(chats, project_id, subproject_id)
        for chat in sort_active([c for c in placed if not is_archived(c)]):
            rows.append({"kind": "chat", "id": chat.get("id"), "depth": depth, "chat": chat,
                         "projectId": project_id, "subprojectId": subproject_id or ""})
        archived = sort_archived([c for c in placed if is_archived(c)])
        if archived:
            key = archived_key(container_id)
            open_ = bool(expanded.get(key))
            rows.append({"kind": "archived", "id": key, "depth": depth, "expanded": open_,
                         "count": len(archived), "name": "", "projectId": project_id,
                         "subprojectId": subproject_id or ""})
            if open_:
                for chat in archived:
                    rows.append({"kind": "chat", "id": chat.get("id"), "depth": depth + 1,
                                 "chat": chat, "projectId": project_id,
                                 "subprojectId": subproject_id or ""})

    for project in _by_name(projects or []):
        pid = project["id"]
        open_ = bool(expanded.get(pid))
        active = [c for c in chats_in(chats, pid, whole_project=True) if not is_archived(c)]
        rows.append({"kind": "project", "id": pid, "depth": 0, "expanded": open_,
                     "count": len(active), "name": project.get("name") or "",
                     "projectId": pid, "subprojectId": ""})
        if not open_:
            continue
        for sub in _by_name(project.get("subprojects") or []):
            sid = sub["id"]
            sub_open = bool(expanded.get(sid))
            count = len([c for c in chats_in(chats, pid, sid) if not is_archived(c)])
            rows.append({"kind": "subproject", "id": sid, "depth": 1, "expanded": sub_open,
                         "count": count, "name": sub.get("name") or "",
                         "projectId": pid, "subprojectId": sid})
            if sub_open:
                add_chats(2, pid, sid, sid)
        add_chats(1, pid, None, pid)
    return rows


def delete_counts(chats, project_id, subproject_id=None) -> int:
    """Chats a delete moves: those of the subproject (they go up to the
    project) or every chat of the project (they end without a project)."""
    if subproject_id:
        return len(chats_in(chats, project_id, subproject_id))
    return len(chats_in(chats, project_id, whole_project=True))
