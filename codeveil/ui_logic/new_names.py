"""Pending NEW_ names grouped for the Names tab of the Context panel.

A pending NEW_ name lists the places where it appears: real file names
of the chat blocks, file names the AI gave in its answers, or "mentioned
in response N". The tab shows each name once, under the first of its
places, and that place under the kind of fragment it came from (the same
groups as the Files tab), plus a "responses" group for names that only
appear in the answers. The other places of a name are listed with it.
"""

from __future__ import annotations

from .attachments import attachment_group, display_name

# Order of the groups in the Names tab.
NEW_NAME_GROUPS = ("snippet", "file", "folder", "pr", "responses")


def _block_groups(blocks) -> dict:
    """File name (real and display name) -> group of the block it is in."""
    groups = {}
    for block in blocks or []:
        if block.get("deleted"):
            continue
        group = attachment_group(block.get("label"), block.get("source"))
        for name in (block.get("filename_real"),
                     display_name(block.get("filename_real"), block.get("label"))):
            if name:
                groups.setdefault(str(name), group)
    return groups


def group_new_names(pending: dict, blocks, kinds: dict = None) -> list:
    """[{group, count, files: [{place, names: [{name, kind, also}]}]}].

    ``pending``: NEW_x -> places (views.chat_view "new_pending").
    ``blocks``: the chat blocks (views.chat_view "blocks").
    ``kinds``: NEW_x -> "class" / "function" / "property" (may lack names).
    Empty groups are left out; the order of names and places is kept.
    """
    kinds = kinds or {}
    by_file = _block_groups(blocks)
    groups = {group: {} for group in NEW_NAME_GROUPS}
    for name, places in (pending or {}).items():
        places = [str(place) for place in places or []] or [""]
        home = places[0]
        group = by_file.get(home, "responses")
        files = groups[group]
        files.setdefault(home, []).append(
            {"name": name, "kind": kinds.get(name, ""), "also": places[1:]})
    result = []
    for group in NEW_NAME_GROUPS:
        files = groups[group]
        if not files:
            continue
        result.append({
            "group": group,
            "count": sum(len(names) for names in files.values()),
            "files": [{"place": place, "names": names} for place, names in files.items()],
        })
    return result
