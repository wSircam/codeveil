"""Rules for the actions of a send that did not go out (Retry, Edit).

When a send fails the composer puts the message and the snippets back in the
box (``compose.restored_text``). Retry takes them out of the box again and
sends once more; Edit makes sure they are in the box and drops the bubble.
These helpers are the pure part of both.
"""

from __future__ import annotations


def has_sent_text(current, sent) -> bool:
    """True if the box still starts with the sent message, as left by
    ``compose.restored_text`` (alone or followed by a blank line and text
    written meanwhile)."""
    current = current or ""
    sent = sent or ""
    return not sent or current == sent or current.startswith(sent + "\n\n")


def strip_sent_text(current, sent) -> str:
    """The box text without the restored message (inverse of
    ``compose.restored_text``)."""
    current = current or ""
    sent = sent or ""
    if not sent:
        return current
    if current == sent:
        return ""
    if current.startswith(sent + "\n\n"):
        return current[len(sent) + 2:]
    return current


def without_items(items, taken) -> list:
    """`items` minus the objects in `taken` (same object, not equal)."""
    ids = {id(item) for item in taken or []}
    return [item for item in items if id(item) not in ids]


def missing_items(items, wanted) -> list:
    """The objects of `wanted` that are not in `items` (same object), in order."""
    present = {id(item) for item in items}
    return [item for item in wanted or [] if id(item) not in present]


def resend_snapshot(record) -> dict:
    """A fresh snapshot to send again from the record of a failed send: the
    same chat, message, snippets and model, with no state of the old try.
    It is never forced: the review the user accepted is not carried over."""
    snapshot = dict(record["snapshot"])
    for name in ("cleared", "restored", "snippets_backup", "force", "reviewed_errors",
                 "reviewed_findings"):
        snapshot.pop(name, None)
    snapshot["fragments"] = [dict(fragment) for fragment in snapshot["fragments"]]
    return snapshot
