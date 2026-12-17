"""Limits and text helpers of attachments: sizes, line counts, file and
folder names, supported extensions, ignored folders."""

from __future__ import annotations

import os
import re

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
