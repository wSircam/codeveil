"""Selecting files and folders to attach: rows of the selection dialog,
notices, labels for same-name files, and adding the checked rows."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Callable

from ... import languages as _languages
from ..messages import Msg, msg
from .common import (
    _SEPARATORS,
    ATTACHMENT_LIMITS,
    IGNORED_FOLDERS,
    _folders,
    base_name,
    count_lines,
    display_name,
    format_size,
    in_ignored_folder,
    is_supported_extension,
    normalize_newlines,
    same_source,
    source_path,
)


@dataclass
class FileEntry:
    """A file offered by a native dialog. `relative_path` is only set when
    a folder was chosen ("folder/sub/File.kt"); `path` is read locally."""

    name: str
    relative_path: str = ""
    size: int = 0
    path: str | None = None


@dataclass
class Row:
    """A file listed in the selection dialog."""

    name: str
    location: str = ""      # only shown in the selection list
    text: str = ""
    lines: int | None = None
    bytes: int = 0
    checked: bool = False
    blocker: Msg | None = None
    notices: list = field(default_factory=list)
    large: bool = False     # starts unchecked and is only checked one by one
    source: str = ""        # local path of the file ("" unknown)
    label: str = ""         # folder suffix of a repeated name (assign_labels)


def classify(entries, extensions) -> dict:
    """{"candidates": [...], "ignored": n, "unsupported": n} (classifyFiles)."""
    result = {"candidates": [], "ignored": 0, "unsupported": 0}
    for entry in entries:
        if in_ignored_folder(entry.relative_path):
            result["ignored"] += 1
        elif not is_supported_extension(entry.name, extensions):
            result["unsupported"] += 1
        else:
            result["candidates"].append(entry)
    return result


def read_local_text(path) -> str:
    """Reads a local file as UTF-8 (invalid bytes replaced, BOM dropped) with
    normalized newlines. Raises OSError if unreadable. This is the only
    function here that touches the disk."""
    with open(path, "rb") as handle:
        data = handle.read()
    return normalize_newlines(data.decode("utf-8-sig", errors="replace"))


def build_row(entry: FileEntry, read_text: Callable[[], str] | None = None) -> Row:
    """Builds the row of a candidate file (readFile). `read_text` returns
    the file text; by default `entry.path` is read from disk."""
    parts = entry.relative_path.split("/")
    parts.pop()
    row = Row(name=base_name(entry.name), location="/".join(parts), bytes=entry.size,
              source=source_path(entry.path))
    if entry.size > ATTACHMENT_LIMITS["max_total_bytes"]:
        row.blocker = msg("attach.overTotal", size=format_size(ATTACHMENT_LIMITS["max_total_bytes"]))
        return row
    try:
        reader = read_text or (lambda: read_local_text(entry.path))
        row.text = normalize_newlines(reader())
    except (OSError, TypeError, ValueError):
        row.blocker = msg("attach.unreadable")
        return row
    if "\x00" in row.text:
        row.blocker = msg("attach.notText")
        row.text = ""
        return row
    row.lines = count_lines(row.text)
    return row


def compute_notices(rows) -> None:
    """Notices per row and default checked state (computeNotices): large
    files start unchecked and a blocker disables the row. Repeated names
    are no longer a problem: they get a folder label (assign_labels)."""
    for row in rows:
        notices = []
        large = (row.lines or 0) > ATTACHMENT_LIMITS["warn_lines"] or \
            row.bytes > ATTACHMENT_LIMITS["warn_bytes"]
        if large and not row.blocker:
            notices.append(msg("attach.large", lines=ATTACHMENT_LIMITS["warn_lines"],
                               size=format_size(ATTACHMENT_LIMITS["warn_bytes"])))
        row.notices = [row.blocker] if row.blocker else notices
        row.large = large
        row.checked = not large and not row.blocker


def row_notices(row: Row) -> list:
    """Notices shown for a row: the fixed ones plus, for a checked file
    with a folder label, the name it is shown with (attach.shownAs)."""
    notices = list(row.notices)
    if row.checked and row.label and row.blocker is None:
        notices.append(msg("attach.shownAs", name=display_name(row.name.strip(), row.label)))
    return notices


def _suffix_label(folders, others, taken) -> str:
    """Shortest folder suffix of `folders` that differs from the same-length
    suffix of every path in `others` and is not a label in `taken`
    (lowercase). All the folders when none is short enough; "" without
    folders."""
    keys = [os.path.normcase(part) for part in folders]
    other_keys = [[os.path.normcase(part) for part in item] for item in others]
    for size in range(1, len(folders) + 1):
        label = "/".join(folders[-size:])
        if label.lower() in taken:
            continue
        if all(item[-size:] != keys[-size:] for item in other_keys):
            return label
    return "/".join(folders)


def assign_labels(rows, fragments=(), blocks=()) -> None:
    """Folder labels of the checked rows (unchecked rows get none).

    A file whose name is used by no other checked row, pending snippet or
    chat block keeps its plain name. Otherwise:
    - a file that is the source of a chat block with that name takes the
      block's label, so a new version lands on the same block;
    - any other file gets the shortest folder suffix that tells it apart
      from the other files with that name ("groups/adapter" vs
      "stages/adapter") and is not the label of another one.
    A chat block without a source (typed snippet or older chat) whose
    label is empty is taken as the same file when the row is alone, as
    before labels existed. The labels are local only."""
    for row in rows:
        row.label = ""
    groups = {}
    for row in rows:
        if row.checked and row.name.strip():
            groups.setdefault(row.name.strip().lower(), []).append(row)
    live_blocks = [b for b in blocks or () if not b.get("deleted")]
    for key, members in groups.items():
        pending = [f for f in fragments or () if (f.get("filename") or "").lower() == key]
        named = [b for b in live_blocks if (b.get("filename_real") or "").lower() == key]
        matched, free = {}, []
        for row in members:
            block = next((b for b in named if b.get("filename_real") == row.name.strip()
                          and same_source(b.get("source"), row.source)), None)
            if block is not None:
                row.label = block.get("label") or ""
                matched[id(block)] = row
            else:
                free.append(row)
        rest = [b for b in named if id(b) not in matched]
        if len(members) == 1 and free and not pending and \
                all(not b.get("source") and not b.get("label") for b in rest):
            continue  # alone: plain name (or the plain block it always was)
        taken = {(b.get("label") or "").lower() for b in rest}
        taken |= {(f.get("label") or "").lower() for f in pending}
        taken |= {row.label.lower() for row in matched.values()}
        for row in free:
            others = [_folders(other.source) for other in members if other is not row]
            others += [_folders(f.get("source")) for f in pending if f.get("source")]
            others += [_folders(b.get("source")) for b in rest if b.get("source")]
            row.label = _suffix_label(_folders(row.source), [o for o in others if o], taken)


def check_all(rows, checked: bool) -> None:
    """"Check all" / "Uncheck all": blocked rows never change, and "Check
    all" skips large files, so a big file in a folder is never sent by
    mistake (they are checked one by one). "Uncheck all" unchecks them."""
    for row in rows:
        if row.blocker is None and not (checked and row.large):
            row.checked = bool(checked)


@dataclass
class Selection:
    """Outcome of process_files: either `error` (a Msg, nothing to show) or
    the rows plus the summary of the selection dialog."""

    error: Msg | None = None
    rows: list = field(default_factory=list)
    summary: Msg | None = None
    with_location: bool = False


def process_files(entries, extensions, read_text=None) -> Selection:
    """Classifies, reads, sorts and annotates the chosen files
    (processFiles). `read_text(entry)` may replace the local reader."""
    entries = list(entries)
    if not entries:
        return Selection()
    result = classify(entries, extensions)
    exts = ", ".join(extensions)
    if not result["candidates"]:
        return Selection(error=msg("attach.noneSupported", list=exts, total=len(entries)))
    if len(result["candidates"]) > ATTACHMENT_LIMITS["max_candidates"]:
        return Selection(error=msg("attach.tooMany", found=len(result["candidates"]),
                                   max=ATTACHMENT_LIMITS["max_candidates"]))
    rows = [build_row(e, (lambda e=e: read_text(e)) if read_text else None)
            for e in result["candidates"]]
    # Case-insensitive name order (the same as localeCompare for ASCII names).
    rows.sort(key=lambda row: (row.name.lower(), row.location))
    compute_notices(rows)
    summary = msg("attach.summary", total=len(entries), list=exts, supported=len(rows),
                  other=result["unsupported"], folders="/, ".join(IGNORED_FOLDERS),
                  ignored=result["ignored"])
    return Selection(None, rows, summary, any(row.location for row in rows))


def identity(row: Row) -> tuple:
    """(lowercase name, lowercase label): what tells two checked rows apart."""
    return row.name.strip().lower(), (row.label or "").lower()


def name_error(row: Row, used: dict, extensions, fragments) -> Msg | None:
    """Name error of a checked row, or None (nameError). `used` counts the
    identities (identity()) of the checked rows. A pending snippet with
    the same name is a duplicate when it is the same file, when either has
    no known file (a typed snippet) or when both ended with the same label;
    another file with that name is fine (it has its own label)."""
    name = row.name.strip()
    if not name:
        return msg("attach.nameRequired")
    if _SEPARATORS.search(name):
        return msg("attach.noFolders")
    if not is_supported_extension(name, extensions):
        return msg("attach.unsupportedExtension", list=", ".join(extensions))
    if used.get(identity(row), 0) > 1:
        return msg("attach.repeatedName")
    for fragment in fragments:
        if (fragment.get("filename") or "").lower() != name.lower():
            continue
        if not fragment.get("source") or not row.source \
                or same_source(fragment.get("source"), row.source) \
                or (fragment.get("label") or "").lower() == (row.label or "").lower():
            return msg("attach.snippetExists")
    return None


@dataclass
class Evaluation:
    """Result of evaluate_selection: per-row name errors (by index), the
    status line and the blocker (None when "Add" is enabled)."""

    row_errors: dict
    status: Msg
    blocker: Msg | None

    @property
    def can_add(self) -> bool:
        return self.blocker is None


def evaluate_selection(rows, fragments, extensions, blocks=()) -> Evaluation:
    """Checks names and caps of the current selection (evaluateSelection)
    after giving repeated names their folder label (assign_labels;
    `blocks` are the chat blocks of the view). Sizes are file bytes for
    the rows and characters for the snippets already pending."""
    assign_labels(rows, fragments, blocks)
    checked = [row for row in rows if row.checked]
    used = {}
    for row in checked:
        used[identity(row)] = used.get(identity(row), 0) + 1
    errors = {}
    for index, row in enumerate(rows):
        error = name_error(row, used, extensions, fragments) if row.checked else None
        if error:
            errors[index] = error
    total = sum(row.bytes for row in checked) + sum(len(f.get("code") or "") for f in fragments)
    count = len(checked) + len(fragments)
    limits = ATTACHMENT_LIMITS
    status = msg("attach.status", checked=len(checked), count=count, max=limits["max_files"],
                 size=format_size(total), maxSize=format_size(limits["max_total_bytes"]))
    blocker = None
    if not checked:
        blocker = msg("attach.checkOne")
    elif count > limits["max_files"]:
        blocker = msg("attach.tooManySnippets", max=limits["max_files"])
    elif total > limits["max_total_bytes"]:
        blocker = msg("attach.tooMuchText", size=format_size(limits["max_total_bytes"]))
    elif errors:
        blocker = msg("attach.fixNames")
    return Evaluation(errors, status, blocker)


def add_selected(rows, fragments, extensions, blocks=()):
    """Turns the checked rows into snippets (addSelected). Returns the new
    fragments, or None if the selection is not valid. Each keeps its whole
    text in `full` (memory only; only `code` travels), its folder label
    and its local source. The language is the one of the extension; the
    variant is detected on the whole text."""
    if not evaluate_selection(rows, fragments, extensions, blocks).can_add:
        return None
    added = []
    for row in rows:
        if not row.checked:
            continue
        name = row.name.strip()
        language = _languages.by_filename(name)
        variant = _languages.detect_variant(language.id, row.text) if language else ""
        added.append({"filename": name, "label": row.label, "code": row.text, "mode": "auto",
                      "full": row.text, "from": None, "to": None,
                      "variant": variant, "variant_auto": True, "source": row.source})
    return added
