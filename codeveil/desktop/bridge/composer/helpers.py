"""Module-level helpers of the composer bridge: task runner shortcut,
local paths and folder scans, pull request fragments."""

from __future__ import annotations

import inspect
import os
from typing import Optional

from PySide6.QtCore import QUrl

from .... import languages as _languages
from ....ui_logic import attachments as att
from ....ui_logic.messages import Msg


def msg_dict(message) -> Optional[dict]:
    """A Msg (or None) as a plain dict for QML."""
    return message.as_dict() if isinstance(message, Msg) else message


def run_long(tasks, fn, on_ok=None, on_error=None, on_event=None):
    """tasks.run for work that waits on the AI provider (sends): it goes
    to the runner's pool for long work when the runner has one
    (`long=True`), so short calls are never queued behind a send."""
    try:
        params = inspect.signature(tasks.run).parameters
    except (TypeError, ValueError):
        params = {}
    if "long" in params:
        return tasks.run(fn, on_ok, on_error, on_event, long=True)
    return tasks.run(fn, on_ok, on_error, on_event)


def local_path(value) -> str:
    """Local file path of a QUrl, a "file:" URL string or a plain path."""
    if isinstance(value, QUrl):
        return value.toLocalFile()
    text = str(value or "")
    if text.startswith("file:"):
        return QUrl(text).toLocalFile()
    return text


def scan_files(paths) -> list:
    """FileEntry list for files chosen one by one (no relative path)."""
    entries = []
    for path in paths:
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0
        entries.append(att.FileEntry(name=os.path.basename(path), size=size, path=path))
    return entries


def scan_folder(root) -> list:
    """FileEntry list for every file below a chosen folder, with a
    relative path "folder/sub/File.kt" that starts with the folder name
    (like the browser's webkitRelativePath). Files inside ignored folders
    are only counted (no stat); symbolic links to folders are not
    followed."""
    root = os.path.abspath(root)
    top = os.path.basename(root.rstrip("\\/")) or root
    entries = []
    for current, folders, files in os.walk(root):
        folders.sort()
        relative = os.path.relpath(current, root)
        parts = [top] + ([] if relative == "." else relative.replace("\\", "/").split("/"))
        ignored = any(part.lower() in att.IGNORED_FOLDERS for part in parts[1:])
        for name in sorted(files):
            path = os.path.join(current, name)
            size = 0
            if not ignored:
                try:
                    size = os.path.getsize(path)
                except OSError:
                    size = 0
            entries.append(att.FileEntry(
                name=name, relative_path="/".join(parts + [name]), size=size, path=path))
    return entries


# Languages whose snippets feed the name autocomplete (code, not markup).
AUTOCOMPLETE_LANGUAGES = ("kotlin", "java", "groovy")


def pr_fragments(items) -> list:
    """Composer snippets ({filename, label, code, ...}) of the base/head
    pieces of a pull request (service.pull_request). Each one is a whole
    attachment (the code is all of its text); the variant is detected."""
    fragments = []
    for item in items:
        name = str(item.get("filename") or "")
        code = str(item.get("code") or "")
        language = _languages.by_filename(name)
        variant = _languages.detect_variant(language.id, code) if language else ""
        fragments.append({"filename": name, "label": str(item.get("label") or ""),
                          "code": code, "mode": "auto", "full": code, "from": None,
                          "to": None, "variant": variant, "variant_auto": True, "source": "",
                          "patch": str(item.get("patch") or "")})
    return fragments


def _box_text(snapshot: dict) -> str:
    """What the box held when a send was taken: it goes back to the box if
    the send fails (never the pull request request added to the message)."""
    return snapshot.get("box_text", snapshot["message"])
