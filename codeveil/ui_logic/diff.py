"""Diffs of a pull request file for the compare window: the GitHub patch as
unified lines or side-by-side rows, or a diff of the two sent sides
when there is no patch."""

from __future__ import annotations

import re

_MARKER_RE = re.compile(r"^\s*(?://|#|<!--)@ai (?:base|head), lines \d+-\d+")


def pair_diff(base: str, head: str) -> list:
    """Unified view of the two sides of a pull request file, GitHub style:
    [{kind, text}] with kind "same", "removed" (only in base), "added"
    (only in head) or "marker" (the //@ai line that says which lines a
    piece is). A file with one side shows all of it as removed or added."""
    import difflib

    def kind_of(line: str, changed: str) -> str:
        return "marker" if _MARKER_RE.match(line) else changed

    old = (base or "").splitlines()
    new = (head or "").splitlines()
    out = []
    matcher = difflib.SequenceMatcher(a=old, b=new, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            out.extend({"kind": kind_of(line, "same"), "text": "  " + line} for line in old[i1:i2])
            continue
        out.extend({"kind": kind_of(line, "removed"), "text": "- " + line} for line in old[i1:i2])
        out.extend({"kind": kind_of(line, "added"), "text": "+ " + line} for line in new[j1:j2])
    return out


_HUNK_RE = re.compile(r"^@@ -([0-9]+)(?:,[0-9]+)? \+([0-9]+)(?:,[0-9]+)? @@")


def patch_lines(patch: str) -> list:
    """Unified view of a GitHub patch, as GitHub shows it: [{kind, text,
    old, new}] with kind "marker" (an @@ hunk header), "same", "removed" or
    "added", and the line numbers of each side (0 where it has none).
    A marker also says how many unchanged lines of the new file come before
    its hunk and are not shown ("skipped") and the code GitHub names after
    the @@ ("context"), so the window can show it as a divider."""
    out = []
    old = new = 0
    for line in (patch or "").splitlines():
        match = _HUNK_RE.match(line)
        if match:
            start_old, start_new = int(match.group(1)), int(match.group(2))
            skipped = max(0, start_new - new) if new else max(0, start_new - 1)
            old, new = start_old, start_new
            out.append({"kind": "marker", "text": line, "old": 0, "new": 0,
                        "skipped": skipped, "context": line[match.end():].lstrip(" @").strip()})
        elif line.startswith("\\"):
            continue  # "\ No newline at end of file"
        elif line.startswith("-"):
            out.append({"kind": "removed", "text": "- " + line[1:], "old": old, "new": 0})
            old += 1
        elif line.startswith("+"):
            out.append({"kind": "added", "text": "+ " + line[1:], "old": 0, "new": new})
            new += 1
        else:
            out.append({"kind": "same", "text": "  " + line[1:], "old": old, "new": new})
            old += 1
            new += 1
    return out


def patch_split(patch: str) -> list:
    """Side by side view of a GitHub patch: rows [{left, right}], each cell
    {kind, text, num} (kind as in pair_split). A run of removed lines faces
    the run of added lines that follows it."""
    rows = []
    removed, added = [], []

    def flush():
        for k in range(max(len(removed), len(added))):
            rows.append({"left": removed[k] if k < len(removed) else _EMPTY_CELL,
                         "right": added[k] if k < len(added) else _EMPTY_CELL})
        removed.clear()
        added.clear()

    for line in patch_lines(patch):
        kind, text = line["kind"], line["text"]
        if kind == "removed":
            if added:
                flush()
            removed.append({"kind": kind, "text": text[2:], "num": line["old"]})
        elif kind == "added":
            added.append({"kind": kind, "text": text[2:], "num": line["new"]})
        else:
            flush()
            if kind == "marker":
                cell = {"kind": kind, "text": text, "num": 0,
                        "skipped": line["skipped"], "context": line["context"]}
                rows.append({"left": cell, "right": dict(cell)})
            else:
                rows.append({"left": {"kind": kind, "text": text[2:], "num": line["old"]},
                             "right": {"kind": kind, "text": text[2:], "num": line["new"]}})
    flush()
    return rows


_EMPTY_CELL = {"kind": "empty", "text": "", "num": 0}


def pair_split(base: str, head: str) -> list:
    """Side by side view of the two sides of a pull request file: rows
    [{left, right}], each cell {kind, text} with kind "same", "removed"
    (left), "added" (right), "marker" or "empty" (no line on that side).
    Changed lines face each other; the longer side gets empty cells."""
    import difflib

    def cell(line, changed: str) -> dict:
        if line is None:
            return dict(_EMPTY_CELL)
        return {"kind": "marker" if _MARKER_RE.match(line) else changed, "text": line,
                "num": 0}

    old = (base or "").splitlines()
    new = (head or "").splitlines()
    rows = []
    matcher = difflib.SequenceMatcher(a=old, b=new, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        left, right = old[i1:i2], new[j1:j2]
        if tag == "equal":
            rows.extend({"left": cell(a, "same"), "right": cell(b, "same")}
                        for a, b in zip(left, right))
            continue
        for k in range(max(len(left), len(right))):
            rows.append({"left": cell(left[k] if k < len(left) else None, "removed"),
                         "right": cell(right[k] if k < len(right) else None, "added")})
    return rows
