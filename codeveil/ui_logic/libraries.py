"""Libraries panel rules (small pure helpers).

The panel lists every library pack for the open chat (chat/packs.py): the
ones on (imported by a send, imported by the files to send, or turned on by
hand), the ones turned off and the rest. The files to send count before
they are sent, so a library can be turned off before its names ever leave
the machine.
"""

from __future__ import annotations

from ..chat import packs
from ..chat.turns import Fragment, detect_packs


def pending_info(fragments) -> tuple:
    """(pack ids imported, names declared) by the files to send: dicts
    with "filename" and "code", as the composer keeps them."""
    found = [Fragment(str(item.get("filename") or ""), str(item.get("code") or ""))
             for item in fragments or () if isinstance(item, dict)]
    return detect_packs(found), packs.declared_names(found)


def panel_rows(chat, pending=(), declared=()) -> list:
    """Rows of the panel for a chat view (or the draft) plus what the files
    to send import and declare (packs.rows). The conflicts are those of
    the chat code and of the files to send together."""
    chat = chat or {}
    found = packs.rows(
        detected=chat.get("library_packs") or (),
        packs_on=chat.get("packs_on") or (),
        packs_off=chat.get("packs_off") or (),
        pending=pending,
        declared=declared,
    )
    saved = chat.get("library_conflicts") or {}
    for row in found:
        extra = saved.get(row["id"]) or []
        if extra:
            row["conflicts"] = sorted(set(row["conflicts"]) | set(extra))
    return found


def choose(chat, pack_id: str, enabled: bool) -> tuple:
    """(packs_on, packs_off) of the chat after turning one pack on or off."""
    chat = chat or {}
    return packs.set_pack(chat.get("packs_on") or (), chat.get("packs_off") or (),
                          pack_id, enabled)


def active_count(rows) -> int:
    return sum(1 for row in rows if row.get("active"))
