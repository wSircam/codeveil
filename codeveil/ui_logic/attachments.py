"""Attachments: accepted files, limits, line ranges, snippets and images.

Port of web/attachments.js, ranges.js, snippets.js, images.js and the
extension helpers of profiles.js. Fragments are plain dicts with the
service payload keys: filename, label, code, mode and, for snippets
attached from a file, full / from / to (whole text kept in memory and the
chosen 1-based inclusive line range). Only `filename` (base name), `label`,
`code` and `mode` are ever sent (see `fragments_payload`).

User facing strings are returned as `Msg`, never translated.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from ..languages import profiles as _profiles
from .messages import Msg, msg

ATTACHMENT_LIMITS = {
    "max_files": 30,                 # cap of snippets in the send
    "max_total_bytes": 1024 * 1024,  # cap of total text in the send
    "warn_lines": 2000,              # more lines: unchecked by default
    "warn_bytes": 200 * 1024,        # more bytes: unchecked by default
    "max_candidates": 300,           # supported files read at once
}

# Folder names that are ignored (lowercase).
IGNORED_FOLDERS = ("build", ".git", ".gradle", ".idea", "node_modules", "pods", "deriveddata")

IMAGE_LIMITS = {"max": 10, "max_bytes": 8 * 1024 * 1024}

_FALLBACK_EXTENSIONS = (".kt", ".kts")
_SEPARATORS = re.compile(r"[\\/]")


# ---------------------------------------------------------------------------
# Text helpers (ranges.js)
# ---------------------------------------------------------------------------

def normalize_newlines(text: str) -> str:
    """CRLF and lone CR become LF (normalizeNewlines)."""
    return re.sub(r"\r\n?", "\n", text)


def count_lines(text) -> int:
    """Number of lines; a trailing newline does not add one (countLines)."""
    if not text:
        return 0
    count = len(text.split("\n"))
    return count - 1 if text.endswith("\n") else count


def format_size(size) -> str:
    """"512 B", "1.5 KB" or "1.50 MB" (formatSize)."""
    if size < 1024:
        return "%d B" % size
    if size < 1024 * 1024:
        return "%.1f KB" % (size / 1024)
    return "%.2f MB" % (size / (1024 * 1024))


def base_name(path) -> str:
    """Name without folders: folder names can be sensitive and are never
    sent (baseName)."""
    return _SEPARATORS.split(str(path))[-1]


def extension_of(name) -> str:
    """Lowercase extension with its dot, or "" (extensionOf). A leading dot
    alone (".gitignore") is not an extension."""
    name = str(name or "")
    index = name.rfind(".")
    return name[index:].lower() if index > 0 else ""


def is_supported_extension(name, extensions) -> bool:
    """True if the file name has one of the accepted extensions."""
    return extension_of(name) in list(extensions)


def in_ignored_folder(relative_path) -> bool:
    """True if a folder below the chosen root is an ignored one
    (inIgnoredFolder). The root folder itself is never ignored, even if it
    is called "build". Expects "folder/sub/File.kt" with "/" separators."""
    parts = str(relative_path or "").split("/")
    parts.pop()
    if parts:
        parts.pop(0)
    return any(part.lower() in IGNORED_FOLDERS for part in parts)


def line_segment(full: str, start, end) -> str:
    """Lines start..end (1-based, inclusive) of `full`; all if start is
    None (lineSegment)."""
    if start is None:
        return full
    lines = full.split("\n")
    if full.endswith("\n"):
        lines.pop()
    return "\n".join(lines[start - 1:end])


# ---------------------------------------------------------------------------
# Profile extensions (profiles.js)
# ---------------------------------------------------------------------------

def profile_extensions(profile_id=None) -> list:
    """Extensions of a chat profile from the language registry (reuses
    codeveil.languages.profiles; the default profile if the id is
    unknown)."""
    profile = _profiles.by_id(profile_id) or _profiles.default()
    return profile.extensions()


def usage_by_extension(blocks, fragments) -> dict:
    """How many times each extension is used in the chat: non-deleted
    blocks (`filename_real`) and pending snippets (usageByExtension)."""
    usage = {}
    names = [b.get("filename_real") for b in blocks or [] if not b.get("deleted")]
    names += [f.get("filename") for f in fragments or []]
    for name in names:
        ext = extension_of(name)
        if ext:
            usage[ext] = usage.get(ext, 0) + 1
    return usage


def sort_by_usage(extensions, usage) -> list:
    """Most used first; ties keep the given order (sortByUsage)."""
    indexed = list(enumerate(extensions))
    indexed.sort(key=lambda pair: (-usage.get(pair[1], 0), pair[0]))
    return [ext for _, ext in indexed]


def supported_extensions(profile_exts, blocks=None, fragments=None) -> list:
    """Extensions accepted by the active profile, most used in the chat
    first; ".kt, .kts" if the profile gives none (supportedExtensions)."""
    exts = list(profile_exts or []) or list(_FALLBACK_EXTENSIONS)
    return sort_by_usage(exts, usage_by_extension(blocks, fragments))


def fit_fragments_to_profile(fragments, allowed):
    """Pending snippets the chat profile does not accept are dropped
    (fitFragmentsToProfile). Returns (kept, removed_names)."""
    allowed = list(allowed)
    kept, removed = [], []
    for fragment in fragments:
        if extension_of(fragment.get("filename")) in allowed:
            kept.append(fragment)
        else:
            removed.append(fragment.get("filename"))
    return kept, removed


# ---------------------------------------------------------------------------
# Fragments, ranges and snippets
# ---------------------------------------------------------------------------

def fragments_payload(fragments) -> list:
    """What is sent: only the base name, label, code and mode of each
    fragment (fragmentsPayload). The whole text and range never travel."""
    return [{"filename": f.get("filename"), "label": f.get("label"),
             "code": f.get("code"), "mode": f.get("mode")} for f in fragments]


def is_attachment(fragment) -> bool:
    """True if the snippet came from a file and keeps its whole text."""
    return isinstance(fragment.get("full"), str)


def range_text(fragment) -> str:
    """Range for the chip, "120-160", or "" if it is the whole file."""
    if not is_attachment(fragment) or fragment.get("from") is None:
        return ""
    return "%d-%d" % (fragment["from"], fragment["to"])


def chip_detail(fragment) -> dict:
    """Detail of a chip: {"range": "120-160" or "", "lines": Msg range.lines}
    (the UI shows `range (lines)` or just the lines text)."""
    return {"range": range_text(fragment),
            "lines": msg("range.lines", count=count_lines(fragment.get("code") or ""))}


@dataclass(frozen=True)
class RangeResult:
    """Result of parse_range: start/end are None if the range covers the
    whole file; `error` is a Msg when invalid."""

    start: int | None = None
    end: int | None = None
    error: Msg | None = None


def parse_range(from_text, to_text, total: int) -> RangeResult:
    """Validates the "from" and "to" fields (parseRange). Empty = no limit
    on that side. Only digits are accepted."""
    first = str(from_text).strip()
    last = str(to_text).strip()
    digits = re.compile(r"[0-9]+")
    if (first and not digits.fullmatch(first)) or (last and not digits.fullmatch(last)):
        return RangeResult(error=msg("range.integers"))
    start = int(first) if first else 1
    end = int(last) if last else total
    if start < 1 or end > total or start > end:
        return RangeResult(error=msg("range.bounds", total=total))
    if start == 1 and end == total:
        return RangeResult()
    return RangeResult(start, end)


def apply_range(fragment, result: RangeResult) -> None:
    """Sets from/to and recomputes the code of an attached snippet."""
    fragment["from"] = result.start
    fragment["to"] = result.end
    fragment["code"] = line_segment(fragment["full"], result.start, result.end)


def fragment_named(fragments, name, except_fragment=None):
    """Fragment of the send with that file name, case-insensitive. Like the
    web, the last match wins (fragmentNamed)."""
    found = None
    for fragment in fragments:
        if fragment is not except_fragment and fragment["filename"].lower() == name.lower():
            found = fragment
    return found


def save_fragment(fragments, name, code, default_extension, extensions,
                  editing=None, from_text="", to_text="") -> Msg | None:
    """Create or edit a snippet (saveFragment). Mutates `fragments` /
    `editing` and returns an error Msg, or None when saved.

    `default_extension` is the type selector value, appended when the name
    has no extension. A new snippet whose file name already exists merges
    into the existing one (code joined with a blank line, and the
    existing one becomes fixed text: full/from/to are dropped).
    """
    name = name.strip()
    if not name:
        return msg("snippet.nameRequired")
    final = name if name.find(".") > 0 else name + default_extension
    if extension_of(final) not in list(extensions):
        return msg("snippet.onlyExtensions", list=", ".join(extensions))
    result = None
    if editing is not None and is_attachment(editing):
        result = parse_range(from_text, to_text, count_lines(editing["full"]))
        if result.error:
            return result.error
    if editing is not None:
        if fragment_named(fragments, final, editing):
            return msg("snippet.duplicateName")
        editing["filename"] = final
        if result is not None:
            apply_range(editing, result)
        else:
            editing["code"] = code
        return None
    existing = fragment_named(fragments, final, None)
    if existing is not None:
        existing["code"] = existing["code"] + "\n\n" + code if existing.get("code") else code
        for key in ("full", "from", "to"):
            existing.pop(key, None)
    else:
        fragments.append({"filename": final, "label": "", "code": code, "mode": "auto"})
    return None


# ---------------------------------------------------------------------------
# Selecting files (attachments.js)
# ---------------------------------------------------------------------------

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
    row = Row(name=base_name(entry.name), location="/".join(parts), bytes=entry.size)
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
    files start unchecked, a blocker disables the row, repeated names
    (case-insensitive) warn."""
    count = {}
    for row in rows:
        count[row.name.lower()] = count.get(row.name.lower(), 0) + 1
    for row in rows:
        notices = []
        large = (row.lines or 0) > ATTACHMENT_LIMITS["warn_lines"] or \
            row.bytes > ATTACHMENT_LIMITS["warn_bytes"]
        if large and not row.blocker:
            notices.append(msg("attach.large", lines=ATTACHMENT_LIMITS["warn_lines"],
                               size=format_size(ATTACHMENT_LIMITS["warn_bytes"])))
        if count[row.name.lower()] > 1:
            notices.append(msg("attach.sameName"))
        row.notices = [row.blocker] if row.blocker else notices
        row.checked = not large and not row.blocker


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
    # The web used localeCompare; lowercase ordering is the same for ASCII names.
    rows.sort(key=lambda row: (row.name.lower(), row.location))
    compute_notices(rows)
    summary = msg("attach.summary", total=len(entries), list=exts, supported=len(rows),
                  other=result["unsupported"], folders="/, ".join(IGNORED_FOLDERS),
                  ignored=result["ignored"])
    return Selection(None, rows, summary, any(row.location for row in rows))


def name_error(row: Row, used: dict, extensions, fragments) -> Msg | None:
    """Name error of a checked row, or None (nameError). `used` counts the
    trimmed lowercase names of the checked rows."""
    name = row.name.strip()
    if not name:
        return msg("attach.nameRequired")
    if _SEPARATORS.search(name):
        return msg("attach.noFolders")
    if not is_supported_extension(name, extensions):
        return msg("attach.unsupportedExtension", list=", ".join(extensions))
    if used.get(name.lower(), 0) > 1:
        return msg("attach.repeatedName")
    if fragment_named(fragments, name, None):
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


def evaluate_selection(rows, fragments, extensions) -> Evaluation:
    """Checks names and caps of the current selection (evaluateSelection).
    Sizes are file bytes for the rows and characters for the snippets
    already pending, as in the web."""
    checked = [row for row in rows if row.checked]
    used = {}
    for row in checked:
        key = row.name.strip().lower()
        used[key] = used.get(key, 0) + 1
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


def add_selected(rows, fragments, extensions):
    """Turns the checked rows into snippets (addSelected). Returns the new
    fragments, or None if the selection is not valid. Each keeps its whole
    text in `full` (memory only; only `code` travels)."""
    if not evaluate_selection(rows, fragments, extensions).can_add:
        return None
    return [{"filename": row.name.strip(), "label": "", "code": row.text, "mode": "auto",
             "full": row.text, "from": None, "to": None} for row in rows if row.checked]


# ---------------------------------------------------------------------------
# Images (images.js)
# ---------------------------------------------------------------------------

def is_image(mime_type) -> bool:
    """True for an image/* MIME type (isImage)."""
    return str(mime_type or "").startswith("image/")


def image_notice() -> Msg:
    """Notice shown while images are attached: they are not sent."""
    return msg("images.notSent")


def check_image(current_count: int, size: int) -> Msg | None:
    """Error for adding one more image, or None (addImages)."""
    if current_count >= IMAGE_LIMITS["max"]:
        return msg("images.max", max=IMAGE_LIMITS["max"])
    if size > IMAGE_LIMITS["max_bytes"]:
        return msg("images.tooLarge", size=format_size(IMAGE_LIMITS["max_bytes"]))
    return None


def image_name(name, mime_type, current_count: int) -> str:
    """Display name of an image: its own, or "image-N.ext" for the generic
    pasted "image.png" or no name (addImages)."""
    if name and name != "image.png":
        return name
    parts = str(mime_type).split("/")
    ext = re.sub(r"[^a-z0-9]", "", (parts[1] if len(parts) > 1 else "") or "png", flags=re.I)
    return "image-%d.%s" % (current_count + 1, ext)


def has_something_to_send(message, fragments, images) -> Msg | None:
    """None when there is something to send; otherwise the notice
    (hasSomethingToSend). Images block the send: they cannot be obfuscated."""
    if images:
        return image_notice()
    if (message or "").strip() or fragments:
        return None
    return msg("send.nothing")
