"""Attachments: accepted files, limits, line ranges, snippets and images.

Rules for attaching files, ranges, snippets and images, and the
language helpers of the composer (which languages and variants a snippet
can take, in which order they are offered). Fragments are plain dicts with
the service payload keys: filename, label, code, mode, variant and, for
snippets attached from a file, full / from / to (whole text kept in memory
and the chosen 1-based inclusive line range). `variant_auto` (memory only)
tells whether the variant was detected rather than chosen. Only
`filename` (base name), `label`, `code`, `mode` and `variant` are ever
sent (see `fragments_payload`).

A fragment's language is never stored: it is the language of its file
name's extension. Nothing here names a language: everything comes from the
language registry or the config languages.

User facing strings are returned as `Msg`, never translated.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from .. import languages as _languages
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

_SEPARATORS = re.compile(r"[\\/]")


# ---------------------------------------------------------------------------
# Text helpers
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
# Languages and variants
# ---------------------------------------------------------------------------

# Display-name keys of languages and variants: language.<id>,
# variant.<language>.<id>, variant.generic and language.withVariant. They
# are data (built here, translated by the UI), never literal msg() keys.
GENERIC_VARIANT_KEY = "variant.generic"
WITH_VARIANT_KEY = "language.withVariant"

# Above either limit the snippet dialog shows a virtualized read-only line
# view instead of a text area (the same limits that leave a file unchecked
# in the selection dialog).
LARGE_LINES = ATTACHMENT_LIMITS["warn_lines"]
LARGE_BYTES = ATTACHMENT_LIMITS["warn_bytes"]


def _variant_entries(language_id, variants) -> list:
    out = []
    for variant in variants or ():
        identifier = variant.get("id") if isinstance(variant, dict) else variant.id
        key = variant.get("name_key") if isinstance(variant, dict) else None
        out.append({"id": str(identifier),
                    "name_key": key or "variant.%s.%s" % (language_id, identifier)})
    return out


def language_entries(config_languages=None) -> list:
    """Languages offered by the UI, from config_json()["languages"]
    (LanguageView): [{id, name_key, extensions, tag, variants: [{id,
    name_key}]}], sorted by id. Without config languages, the registry.

    SHIM(PR B): PR B adds name_key, tag and variants to LanguageView. Until
    then the missing fields are filled from the language registry; once B is
    merged the config always carries them and this only normalizes.
    """
    source = list(config_languages or [])
    if not source:
        source = [{"id": language.id} for language in _languages.all_languages()]
    entries = []
    for item in source:
        identifier = str(item.get("id") or "")
        registered = _languages.by_id(identifier)
        if not identifier:
            continue
        extensions = item.get("extensions")
        if extensions is None and registered is not None:
            extensions = registered.extensions
        variants = item.get("variants")
        if variants is None and registered is not None:
            variants = registered.variants
        tag = item.get("tag")
        if tag is None:
            tag = registered.fence_tags[0] if registered is not None and registered.fence_tags else ""
        entries.append({
            "id": identifier,
            "name_key": item.get("name_key") or "language." + identifier,
            "extensions": [str(ext).lower() for ext in extensions or ()],
            "tag": str(tag or ""),
            "variants": _variant_entries(identifier, variants),
        })
    entries.sort(key=lambda entry: entry["id"])
    return entries


def all_extensions(entries) -> list:
    """Every extension of the given languages, alphabetical."""
    return sorted({ext for entry in entries for ext in entry["extensions"]})


def entry_by_id(entries, language_id):
    """Language entry with that id, or None."""
    for entry in entries:
        if entry["id"] == language_id:
            return entry
    return None


def language_of_name(name, entries):
    """Language entry of a file name's extension, or None: the extension
    decides the language (never the content)."""
    ext = extension_of(name)
    if not ext:
        return None
    for entry in entries:
        if ext in entry["extensions"]:
            return entry
    return None


def order_by_usage(items, usage, key=None) -> tuple:
    """(used, rest): `used` are the items with usage > 0 in this chat, most
    used first (ties alphabetical); `rest` the others, alphabetical. A new
    chat (nothing used) gives ([], all items alphabetical). `key` gives the
    usage and sort key of an item (the item itself by default)."""
    key = key or (lambda item: item)
    ordered = sorted(items, key=lambda item: str(key(item)).lower())
    used = [item for item in ordered if usage.get(key(item), 0) > 0]
    used.sort(key=lambda item: -usage.get(key(item), 0))  # stable: ties stay alphabetical
    rest = [item for item in ordered if usage.get(key(item), 0) <= 0]
    return used, rest


def usage_by_extension(blocks, fragments) -> dict:
    """How many times each extension is used in the chat: non-deleted
    blocks (`filename_real`) and pending snippets (usageByExtension)."""
    usage = {}
    for name in _chat_names(blocks, fragments):
        ext = extension_of(name)
        if ext:
            usage[ext] = usage.get(ext, 0) + 1
    return usage


def usage_by_language(blocks, fragments, entries) -> dict:
    """How many blocks and pending snippets of the chat use each language."""
    usage = {}
    for name in _chat_names(blocks, fragments):
        entry = language_of_name(name, entries)
        if entry is not None:
            usage[entry["id"]] = usage.get(entry["id"], 0) + 1
    return usage


def _chat_names(blocks, fragments) -> list:
    names = [b.get("filename_real") for b in blocks or [] if not b.get("deleted")]
    return names + [f.get("filename") for f in fragments or []]


def supported_extensions(entries, blocks=None, fragments=None) -> list:
    """Extensions for the file dialog filter: the ones used in this chat
    first (most used first), then the rest alphabetical."""
    used, rest = order_by_usage(all_extensions(entries), usage_by_extension(blocks, fragments))
    return used + rest


def language_options(entries, blocks=None, fragments=None) -> dict:
    """Language combo of the snippet dialog: {"items": entries in order,
    "divider": index of the first unused item when there are used and
    unused ones, else -1}."""
    used, rest = order_by_usage(entries, usage_by_language(blocks, fragments, entries),
                                key=lambda entry: entry["id"])
    divider = len(used) if used and rest else -1
    return {"items": used + rest, "divider": divider}


def last_language(blocks, fragments, entries) -> str:
    """Language id of the last snippet added in this chat: the last pending
    snippet, else the last non-deleted block; "" in a new chat."""
    names = _chat_names(blocks, fragments)
    for name in reversed(names):
        entry = language_of_name(name, entries)
        if entry is not None:
            return entry["id"]
    return ""


def variant_options(entry) -> list:
    """Variant combo options of a language: [] when it declares none (the
    combo is hidden), else the generic variant and the declared ones."""
    if not entry or not entry.get("variants"):
        return []
    return [{"id": "", "name_key": GENERIC_VARIANT_KEY}] + list(entry["variants"])


def valid_variant(entry, variant_id) -> bool:
    """True if variant_id is the generic variant or declared by the language."""
    if not variant_id:
        return True
    return any(v["id"] == variant_id for v in (entry or {}).get("variants") or [])


def detect_variant(entry, text) -> str:
    """Variant detected on the text within the language (markers of the
    language module, first 256 KB); "" when none or no language."""
    if not entry or not entry.get("variants"):
        return ""
    return _languages.detect_variant(entry["id"], text or "")


def variant_after_detection(touched, current, detected) -> dict:
    """Variant combo state after a detection run: {variant, auto, glow}.

    Once the user touched the combo, detection no longer changes it (auto
    false). Otherwise the detected variant is taken; `auto` says it was
    detected (non-generic) and `glow` asks for the AI glow when the
    detection just set a new non-generic variant."""
    if touched:
        return {"variant": current, "auto": False, "glow": False}
    return {"variant": detected, "auto": bool(detected),
            "glow": bool(detected) and detected != current}


def auto_tag(fragment) -> bool:
    """True when the "auto" tag shows: a non-generic variant that was
    detected, not chosen by the user (`variant_auto`)."""
    return bool(fragment.get("variant")) and bool(fragment.get("variant_auto"))


def rename_for_language(name, entry) -> str:
    """File name after choosing a language: an extension of another
    language (or an unknown one) is replaced by the language's main
    extension; a name without one is left alone (saving adds it)."""
    name = str(name or "")
    if not entry or not entry["extensions"]:
        return name
    ext = extension_of(name)
    if not ext or ext in entry["extensions"]:
        return name
    return name[:len(name) - len(ext)] + entry["extensions"][0]


def is_large_text(text) -> bool:
    """True above LARGE_LINES lines or LARGE_BYTES bytes (UTF-8)."""
    text = text or ""
    if len(text) > LARGE_BYTES or count_lines(text) > LARGE_LINES:
        return True
    return len(text.encode("utf-8")) > LARGE_BYTES


def name_msg(name_key) -> Msg:
    """Display name of a language or variant (its i18n key)."""
    return Msg(name_key, {})


def unit_msg(entry, variant_id="") -> Msg:
    """"XML" for the generic variant, "XML (Android)" for a variant
    (language.withVariant)."""
    language = name_msg(entry["name_key"])
    for variant in entry.get("variants") or []:
        if variant_id and variant["id"] == variant_id:
            return Msg(WITH_VARIANT_KEY, {"language": language,
                                          "variant": name_msg(variant["name_key"])})
    return language


def pill_label(fragment, entries) -> Msg:
    """Text of a snippet chip: "name - Language" or "name - Language -
    Variant" (attachment.pill / attachment.pillVariant; the variant only
    when non-generic). Every pending snippet has a supported extension."""
    name = fragment.get("filename") or ""
    entry = language_of_name(name, entries)
    if entry is None:
        return msg("attachment.pill", name=name, language="")
    variant_id = fragment.get("variant") or ""
    for variant in entry["variants"]:
        if variant_id and variant["id"] == variant_id:
            return msg("attachment.pillVariant", name=name,
                       language=name_msg(entry["name_key"]), variant=name_msg(variant["name_key"]))
    return msg("attachment.pill", name=name, language=name_msg(entry["name_key"]))

# ---------------------------------------------------------------------------
# Fragments, ranges and snippets
# ---------------------------------------------------------------------------

def fragments_payload(fragments) -> list:
    """What is sent: only the base name, label, code, mode and variant of
    each fragment (fragmentsPayload). The whole text and range never
    travel. The variant is the one the user sees ("" generic); a fragment
    that never got one asks the service to detect it ("auto")."""
    return [{"filename": f.get("filename"), "label": f.get("label"),
             "code": f.get("code"), "mode": f.get("mode"),
             "variant": f.get("variant") if f.get("variant") is not None else _languages.AUTO_VARIANT}
            for f in fragments]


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
    """Fragment of the send with that file name, case-insensitive. The last
    match wins (fragmentNamed)."""
    found = None
    for fragment in fragments:
        if fragment is not except_fragment and fragment["filename"].lower() == name.lower():
            found = fragment
    return found


def save_fragment(fragments, name, code, language, entries, editing=None,
                  from_text="", to_text="", variant="", variant_auto=False) -> Msg | None:
    """Create or edit a snippet (saveFragment). Mutates `fragments` /
    `editing` and returns an error Msg, or None when saved.

    `language` is the language entry chosen in the dialog (or None): its
    main extension is appended when the name has none. A name with an
    extension keeps it and that extension decides the language. `variant`
    is the Variant combo value and `variant_auto` is True while the user
    has not chosen it (it was detected); a variant the final language does
    not declare is replaced by detection. A new snippet whose
    file name already exists merges into the existing one (code joined with
    a blank line, and the existing one becomes fixed text: full/from/to are
    dropped; its variant stays).
    """
    extensions = all_extensions(entries)
    name = name.strip()
    if not name:
        return msg("snippet.nameRequired")
    if name.find(".") > 0:
        final = name
    elif language and language["extensions"]:
        final = name + language["extensions"][0]
    else:
        final = name
    entry = language_of_name(final, entries)
    if entry is None:
        return msg("snippet.onlyExtensions", list=", ".join(extensions))
    result = None
    if editing is not None and is_attachment(editing):
        result = parse_range(from_text, to_text, count_lines(editing["full"]))
        if result.error:
            return result.error
    variant = str(variant or "")
    variant_auto = bool(variant_auto)
    if not valid_variant(entry, variant):
        variant = detect_variant(entry, (editing or {}).get("full") or code)
        variant_auto = True
    if editing is not None:
        if fragment_named(fragments, final, editing):
            return msg("snippet.duplicateName")
        editing["filename"] = final
        editing["variant"] = variant
        editing["variant_auto"] = variant_auto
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
        fragments.append({"filename": final, "label": "", "code": code, "mode": "auto",
                          "variant": variant, "variant_auto": variant_auto})
    return None


# ---------------------------------------------------------------------------
# Selecting files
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
    # Case-insensitive name order (the same as localeCompare for ASCII names).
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
    already pending."""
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
    text in `full` (memory only; only `code` travels). The language is the
    one of the extension; the variant is detected on the whole text."""
    if not evaluate_selection(rows, fragments, extensions).can_add:
        return None
    added = []
    for row in rows:
        if not row.checked:
            continue
        name = row.name.strip()
        language = _languages.by_filename(name)
        variant = _languages.detect_variant(language.id, row.text) if language else ""
        added.append({"filename": name, "label": "", "code": row.text, "mode": "auto",
                      "full": row.text, "from": None, "to": None,
                      "variant": variant, "variant_auto": True})
    return added


# ---------------------------------------------------------------------------
# Images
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


# ---------------------------------------------------------------------------
# AI code blocks: language per block
# ---------------------------------------------------------------------------

# Sources of a block's language (chat.response.block_language): the ones
# guessed for the user show the "auto" tag; "none" is plain text with a
# warning.
AUTO_SOURCES = ("lexer", "single")
UNKNOWN_SOURCE = "none"


def chat_units(blocks, entries) -> list:
    """(language id, variant id) of the chat's non-deleted blocks, without
    repeats, sorted by (language id, variant id)."""
    units = set()
    for block in blocks or []:
        if block.get("deleted"):
            continue
        entry = language_of_name(block.get("filename_real"), entries)
        if entry is not None:
            variant = str(block.get("variant") or "")
            units.add((entry["id"], variant if valid_variant(entry, variant) else ""))
    return sorted(units)


def block_language_options(blocks, entries) -> dict:
    """Options of the "Language [variant]" selector of an AI code block:
    {"items": [{"language", "variant", "label": Msg}], "dividers": [index of
    the first item of each group after the first]}. Groups: the chat's
    units; the other registered languages and their variants
    (alphabetical); Plain text (language "")."""
    used = chat_units(blocks, entries)
    every = []
    for entry in entries:
        every.append((entry["id"], ""))
        every.extend((entry["id"], variant["id"]) for variant in entry["variants"])
    rest = sorted(unit for unit in every if unit not in used)
    items, dividers = [], []

    def add(units):
        if items and units:
            dividers.append(len(items))
        for language_id, variant_id in units:
            entry = entry_by_id(entries, language_id)
            items.append({"language": language_id, "variant": variant_id,
                          "label": unit_msg(entry, variant_id)})

    add(used)
    add(rest)
    dividers.append(len(items))
    items.append({"language": "", "variant": "", "label": msg("timeline.plainText")})
    return {"items": items, "dividers": dividers}


def block_language_state(segment, entries) -> dict:
    """Language of an AI code block for its header: {language, variant,
    source, auto (show the "auto" tag), unknown (plain text: warning)}.

    SHIM(PR B): PR B adds language, variant, source and variant_auto to
    the response segments. A segment without them (before B) gets the
    language of its fence tag or file name, else plain text."""
    language = segment.get("language")
    if language is None:
        found = _languages.by_fence_tag(segment.get("lang") or "")
        source = "tag"
        if found is None:
            found = _languages.by_filename(segment.get("name") or "")
            source = "name"
        language = found.id if found is not None else ""
        source = source if found is not None else UNKNOWN_SOURCE
    else:
        source = str(segment.get("source") or "")
    language = str(language or "")
    entry = entry_by_id(entries, language)
    variant = str(segment.get("variant") or "")
    if entry is None or not valid_variant(entry, variant):
        variant = ""
    if entry is None:
        language = ""
    return {
        "language": language,
        "variant": variant,
        "source": source,
        "auto": source in AUTO_SOURCES or (bool(variant) and bool(segment.get("variant_auto"))),
        "unknown": source == UNKNOWN_SOURCE,
    }
