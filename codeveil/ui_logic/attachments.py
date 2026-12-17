"""Attachments: accepted files, limits, line ranges, snippets and images.

Rules for attaching files, ranges, snippets and images, and the
language helpers of the composer (which languages and variants a snippet
can take, in which order they are offered). Fragments are plain dicts with
the service payload keys: filename, label, code, mode, variant and, for
snippets attached from a file, full / from / to (whole text kept in memory
and the chosen 1-based inclusive line range). `variant_auto` (memory only)
tells whether the variant was detected rather than chosen. Only
`filename` (base name), `label`, `code`, `mode`, `variant` and `source`
go to the service (see `fragments_payload`), and only the code and an
alias of the file name reach the AI.

Files with the same name from different folders get a local `label`: the
shortest folder suffix that tells them apart ("groups/adapter"), shown as
"groups/adapter/File.kt" (`display_name`). `source` is the local path of
an attached file: it lets the same file land on the same chat block when
it is attached again. Neither ever reaches the AI, which tells the blocks
apart by their alias ("Cls1.kt", "Cls1.kt #2").

A fragment's language is never stored: it is the language of its file
name's extension. Nothing here names a language: everything comes from the
language registry or the config languages.

User facing strings are returned as `Msg`, never translated.
"""

from __future__ import annotations

import os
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


def display_name(filename, label="") -> str:
    """Local name of a snippet or block: "groups/adapter/File.kt" with a
    label, the file name alone without one (chat.chats.display_name)."""
    filename = str(filename or "")
    return "%s/%s" % (label, filename) if label else filename


def source_path(path) -> str:
    """Local path of an attached file as stored ("/" separators, absolute),
    or "" without one."""
    if not path:
        return ""
    return os.path.abspath(str(path)).replace("\\", "/")


def same_source(first, second) -> bool:
    """True when both are the same known local file."""
    return bool(first) and bool(second) and \
        os.path.normcase(source_path(first)) == os.path.normcase(source_path(second))


def _folders(source) -> list:
    """Folders of a local path, outermost first ([] without a path)."""
    return source_path(source).split("/")[:-1] if source else []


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


def language_entries(config_languages=None) -> list:
    """Languages offered by the UI: [{id, name_key, extensions, tag,
    variants: [{id, name_key}]}], sorted by id. From
    config_json()["languages"] (LanguageView); without it (a bridge with
    no config at hand) the same view of the language registry."""
    source = list(config_languages or []) or _languages.for_config()
    entries = []
    for item in source:
        identifier = str(item.get("id") or "")
        if not identifier:
            continue
        entries.append({
            "id": identifier,
            "name_key": item.get("name_key") or "language." + identifier,
            "extensions": [str(ext).lower() for ext in item.get("extensions") or ()],
            "tag": str(item.get("tag") or ""),
            "variants": [{"id": str(v.get("id")),
                          "name_key": v.get("name_key") or "variant.%s.%s" % (identifier, v.get("id"))}
                         for v in item.get("variants") or ()],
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
    when non-generic). The name is the display name (with the folder label
    of a repeated file name). Every pending snippet has a supported
    extension."""
    name = display_name(fragment.get("filename"), fragment.get("label"))
    entry = language_of_name(fragment.get("filename"), entries)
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
    """What goes to the service: only the base name, label, code, mode,
    variant and local source of each fragment (fragmentsPayload). The
    whole text and range never travel. The variant is the one the user
    sees ("" generic); a fragment that never got one asks the service to
    detect it ("auto"). The label and the source stay in the chat: the AI
    only gets the code under an alias of the file name."""
    return [{"filename": f.get("filename"), "label": f.get("label") or "",
             "code": f.get("code"), "mode": f.get("mode"),
             "variant": f.get("variant") if f.get("variant") is not None else _languages.AUTO_VARIANT,
             "source": f.get("source") or ""}
            for f in fragments]


# Groups of the Files tab, in their order.
ATTACHMENT_GROUPS = ("snippet", "file", "folder", "pr", "image")
_PR_LABEL_PREFIXES = ("base/", "head/")


def attachment_group(label, source) -> str:
    """Group of a snippet or a sent block in the Files tab: "file" (picked
    from disk), "folder" (from a chosen folder: it keeps a folder label),
    "pr" (a pull request piece: base/ or head/ label, no local source) or
    "snippet" (typed or pasted)."""
    label = str(label or "")
    if source:
        return "folder" if label else "file"
    if label.startswith(_PR_LABEL_PREFIXES):
        return "pr"
    return "snippet"


def pr_pairs(fragments) -> list:
    """How the pull request pieces pair up in the Files tab: one entry per
    snippet, {"pair": key, "side": "base"/"head", "lead": bool, "sides":
    [...]} for a pull request piece (the base and head of one changed file
    share the key folder/name; the first of them leads and shows the pair,
    the other is folded into it) and {"pair": "", "side": "", "lead": True,
    "sides": []} for any other snippet. A renamed file has two names, so
    each side stays on its own."""
    keys = []
    for fragment in fragments:
        label = str(fragment.get("label") or "")
        if attachment_group(label, fragment.get("source")) != "pr":
            keys.append(None)
            continue
        side, _, folder = label.partition("/")
        keys.append((side, folder + "/" + str(fragment.get("filename") or "")))
    sides = {}
    for key in keys:
        if key is not None:
            sides.setdefault(key[1], [])
            if key[0] not in sides[key[1]]:
                sides[key[1]].append(key[0])
    out = []
    seen = set()
    for key in keys:
        if key is None:
            out.append({"pair": "", "side": "", "lead": True, "sides": []})
            continue
        out.append({"pair": key[1], "side": key[0], "lead": key[1] not in seen,
                    "sides": sorted(sides[key[1]], key=("base", "head").index)})
        seen.add(key[1])
    return out


_MARKER_RE = re.compile(r"^\s*(?://|#|<!--)@ai (?:base|head), lines (\d+)-(\d+)")
# A marker line stands for this in the diff, so the markers of the two
# sides (different line ranges) match each other.
_MARKER_KEY = "\x00@ai-marker"


def _marked_lines(text: str):
    """Lines of a side with each //@ai marker replaced by _MARKER_KEY, and
    the line range (first, last) of each marker in order."""
    lines, ranges = [], []
    for line in (text or "").splitlines():
        match = _MARKER_RE.match(line)
        if match:
            lines.append(_MARKER_KEY)
            ranges.append((int(match.group(1)), int(match.group(2))))
        else:
            lines.append(line)
    return lines, ranges


def fix_range(fix: str):
    """(first, last) head lines that a fix the AI suggests replaces, from
    the //@ai head, lines A-B comment on its first line; None without it."""
    first_line = (fix or "").lstrip("\n").split("\n", 1)[0]
    match = _MARKER_RE.match(first_line)
    if match is None or "@ai head," not in first_line:
        return None
    return int(match.group(1)), int(match.group(2))


def fix_before(head: str, fix: str) -> str:
    """The sent After lines that a suggested fix replaces, after a marker
    like the fix's own (same comment style, the range actually found), so
    Before and the fix line up with the file's numbers in the compare
    window; "" when the fix names no range or none of its lines was sent."""
    wanted = fix_range(fix)
    if wanted is None:
        return ""
    lines = (head or "").split("\n")
    found = [(number, line) for number, line in zip(line_numbers(head or ""), lines)
             if number and wanted[0] <= number <= wanted[1]]
    if not found:
        return ""
    marker = (fix or "").lstrip("\n").split("\n", 1)[0]
    marker = re.sub(r"lines \d+-\d+", "lines %d-%d" % (found[0][0], found[-1][0]), marker, count=1)
    return "\n".join([marker] + [line for _number, line in found])


def line_numbers(text: str) -> list:
    """The file's own number of each line of a piece of code as it is shown:
    a //@ai marker line has 0 and makes the next line start at its range's
    first line; without markers the lines count from 1."""
    numbers, next_line = [], 1
    for line in (text or "").split("\n"):
        match = _MARKER_RE.match(line)
        if match:
            numbers.append(0)
            next_line = int(match.group(1))
        else:
            numbers.append(next_line)
            next_line += 1
    if (text or "").endswith("\n"):
        numbers[-1] = 0  # the empty line after a final line break
    return numbers


def _gaps(ranges) -> list:
    """Unchanged lines hidden before each piece: the first line of a range
    minus the end of the previous one."""
    out, end = [], 0
    for first, last in ranges:
        out.append(max(0, first - end - 1))
        end = last
    return out


def _marker_cell(text: str, skipped: int) -> dict:
    """A //@ai marker as a divider between two pieces of the file."""
    return {"kind": "marker", "text": text, "num": 0, "old": 0, "new": 0,
            "skipped": skipped, "context": ""}


def pair_diff(base: str, head: str) -> list:
    """Unified view of the two sides of a pull request file, GitHub style:
    [{kind, text}] with kind "same", "removed" (only in base), "added"
    (only in head) or "marker" (the //@ai line that says which lines a
    piece is). A file with one side shows all of it as removed or added.
    The markers of both sides match each other and become dividers that
    say how many unchanged lines lie between two pieces ("skipped", from the
    head side's ranges, or base's where head has none)."""
    import difflib

    old, old_ranges = _marked_lines(base)
    new, new_ranges = _marked_lines(head)
    old_nums = [n for n in line_numbers(base or "")]
    new_nums = [n for n in line_numbers(head or "")]
    old_gaps, new_gaps = _gaps(old_ranges), _gaps(new_ranges)
    counts = {"old": 0, "new": 0}

    def marker(side: str) -> dict:
        index = counts[side]
        counts[side] += 1
        gaps, ranges = (new_gaps, new_ranges) if side == "new" else (old_gaps, old_ranges)
        first, last = ranges[index]
        return _marker_cell("lines %d-%d" % (first, last), gaps[index])

    def num(nums, index):
        return nums[index] if index < len(nums) else 0

    def row(line: str, kind: str, prefix: str, side: str, index: int) -> dict:
        if line == _MARKER_KEY:
            return marker(side)
        if side == "old":
            return {"kind": kind, "text": prefix + line, "old": num(old_nums, index), "new": 0}
        return {"kind": kind, "text": prefix + line, "old": 0, "new": num(new_nums, index)}

    out = []
    matcher = difflib.SequenceMatcher(a=old, b=new, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for k, line in enumerate(old[i1:i2]):
                if line == _MARKER_KEY:
                    counts["old"] += 1
                    out.append(marker("new"))
                else:
                    out.append({"kind": "same", "text": "  " + line,
                                "old": num(old_nums, i1 + k), "new": num(new_nums, j1 + k)})
            continue
        out.extend(row(line, "removed", "- ", "old", i1 + k) for k, line in enumerate(old[i1:i2]))
        out.extend(row(line, "added", "+ ", "new", j1 + k) for k, line in enumerate(new[j1:j2]))
    if out and out[0]["kind"] == "marker" and not out[0].get("skipped"):
        out.pop(0)  # a piece that starts at line 1 needs no divider above it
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

    old, old_ranges = _marked_lines(base)
    new, new_ranges = _marked_lines(head)
    gaps = {"old": _gaps(old_ranges), "new": _gaps(new_ranges)}
    ranges = {"old": old_ranges, "new": new_ranges}
    counts = {"old": 0, "new": 0}

    def marker(side: str) -> dict:
        index = counts[side]
        counts[side] += 1
        first, last = ranges[side][index]
        return _marker_cell("lines %d-%d" % (first, last), gaps[side][index])

    nums = {"old": line_numbers(base or ""), "new": line_numbers(head or "")}

    def cell(line, changed: str, side: str = "", index: int = 0) -> dict:
        if line is None:
            return dict(_EMPTY_CELL)
        number = nums[side][index] if side and index < len(nums[side]) else 0
        return {"kind": changed, "text": line, "num": number}

    rows = []
    matcher = difflib.SequenceMatcher(a=old, b=new, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        left, right = old[i1:i2], new[j1:j2]
        if tag == "equal":
            for k, (a, b) in enumerate(zip(left, right)):
                if a == _MARKER_KEY:
                    counts["old"] += 1
                    divider = marker("new")
                    rows.append({"left": divider, "right": divider})
                else:
                    rows.append({"left": cell(a, "same", "old", i1 + k),
                                 "right": cell(b, "same", "new", j1 + k)})
            continue
        for k in range(max(len(left), len(right))):
            a = left[k] if k < len(left) else None
            b = right[k] if k < len(right) else None
            ia, ib = i1 + k, j1 + k
            if a == _MARKER_KEY or b == _MARKER_KEY:
                # A marker on one side only: one divider across the row; the
                # other side's line, if any, goes on a row of its own.
                if a == _MARKER_KEY:
                    divider = marker("old")
                    rows.append({"left": divider, "right": divider})
                    a = None
                if b == _MARKER_KEY:
                    divider = marker("new")
                    rows.append({"left": divider, "right": divider})
                    b = None
                if a is None and b is None:
                    continue
            rows.append({"left": cell(a, "removed", "old", ia), "right": cell(b, "added", "new", ib)})
    if rows and rows[0]["left"]["kind"] == "marker" and not rows[0]["left"].get("skipped"):
        rows.pop(0)  # a piece that starts at line 1 needs no divider above it
    return rows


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


def fragment_named(fragments, name, except_fragment=None, label=""):
    """Fragment of the send with that file name and label, case-insensitive.
    The last match wins (fragmentNamed)."""
    found = None
    label = (label or "").lower()
    for fragment in fragments:
        if fragment is not except_fragment and fragment["filename"].lower() == name.lower() \
                and (fragment.get("label") or "").lower() == label:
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
        if fragment_named(fragments, final, editing, editing.get("label")):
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
    """Language of an AI code block for its header, from the response
    segment (chat.response.block_language): {language ("" plain text),
    variant, source, auto (show the "auto" tag: guessed for the user or a
    detected variant), unknown (no language fit: plain text with a
    warning)}."""
    source = str(segment.get("source") or "")
    language = str(segment.get("language") or "")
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
