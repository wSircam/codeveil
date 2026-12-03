"""Free-form model response in API mode.

The response is stored OBFUSCATED in the turn and served RESTORED. There
is no strict format: it is split into text segments and code blocks
fenced with ``` (or ~~~). The text is restored with restore_prose and
each block with restore_code, using the lexer of the block language (tag
```swift / ```kotlin or the extension of the alias file name; Kotlin by
default). NEW_ names are left as they are and listed as pending naming.
"""

from __future__ import annotations

import re

from .. import languages
from ..core.report import NEW_WORD_RE
from ..core.restore import restore_code, restore_filename, restore_prose

FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
# A line that only says "File: X" (with optional bold or backticks).
FILE_RE = re.compile(
    r"^\s*(?:\*\*)?file\s*:\s*(?:\*\*)?\s*`?([^`\s*]+)`?\s*(?:\*\*)?\s*:?\s*$",
    re.IGNORECASE,
)
NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*\.[A-Za-z0-9]+$")


def split_segments(text: str) -> list:
    """Segments {type: text|code, ...} of the text, without restoring.

    A code block carries lang, name (file alias taken from the info
    string or from a "File: X" line right before) and code. A block
    without a closing fence runs to the end.
    """
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    segments = []
    prose = []
    index = 0
    while index < len(lines):
        opening = FENCE_RE.match(lines[index])
        if opening is None:
            prose.append(lines[index])
            index += 1
            continue
        mark = opening.group(1)
        info = opening.group(2).strip().split()
        lang = info[0] if info else ""
        name = _file_name(info, prose)
        code = []
        index += 1
        while index < len(lines):
            line = lines[index].strip()
            if line.startswith(mark[0] * len(mark)) and not line.strip(mark[0]):
                index += 1
                break
            code.append(lines[index])
            index += 1
        _add_prose(segments, prose)
        prose = []
        segments.append(
            {"type": "code", "lang": lang, "name": name, "code": "\n".join(code)}
        )
    _add_prose(segments, prose)
    return segments


def _file_name(info: list, prose: list) -> str:
    """File alias from the info string or from the previous File: X line.

    If it comes from the "File: X" line, that line is removed from the
    prose (the UI already shows the name in the block header).
    """
    for word in info[1:] if info else []:
        word = word.strip("`\"'")
        if word.lower().startswith(("title=", "file=")):
            word = word.split("=", 1)[1].strip("`\"'")
        if NAME_RE.match(word):
            return word
    if info and NAME_RE.match(info[0]):
        return info[0]
    for index in range(len(prose) - 1, -1, -1):
        if not prose[index].strip():
            continue
        found = FILE_RE.match(prose[index])
        if found is None:
            return ""
        del prose[index:]
        return found.group(1).rstrip(":")
    return ""


def _add_prose(segments: list, prose: list) -> None:
    """Adds a text segment if it has content."""
    text = "\n".join(prose).strip("\n")
    if text.strip():
        segments.append({"type": "text", "text": text})


def block_language(lang: str, name: str):
    """Language of a fenced block: tag (```swift), then the extension of
    the alias file name; None if neither gives one (restore_code then
    restores the block as plain text: there is no default language)."""
    by_tag = languages.by_fence_tag(lang)
    if by_tag is not None:
        return by_tag
    if languages.extension(name):
        by_name = languages.by_filename(name)
        if by_name is not None:
            return by_name
    return None


def _warnings_from(restored, warnings: list, where: str = "") -> None:
    """Adds the warnings of a RestoreResult as short texts.

    Only obfuscated or generic text: unknown aliases (as the model wrote
    them), compound names with their suggestion (the UI already shows
    real names) and restore_code warnings.
    """
    prefix = (where + ": ") if where else ""
    texts = ["unknown alias: " + alias for alias in restored.unknown_aliases]
    for item in restored.suspicious:
        texts.append("compound name: %s (maybe %s)" % (
            item.get("token", ""), item.get("suggestion", "")))
    texts.extend(restored.warnings)
    for text in texts:
        if prefix + text not in warnings:
            warnings.append(prefix + text)


def restore_response(text: str, mapping) -> dict:
    """Restored response: segments, full text, NEW_ names seen and
    restoration warnings (unknown aliases, compounds, warnings)."""
    segments = []
    new_names = {}
    warnings = []
    for segment in split_segments(text):
        if segment["type"] == "text":
            restored = restore_prose(segment["text"], mapping)
            segments.append({"type": "text", "text": restored.text})
            _add_counts(new_names, restored.new_names)
            _warnings_from(restored, warnings)
            continue
        language = block_language(segment["lang"], segment["name"])
        restored = restore_code(segment["code"], mapping, language)
        _add_counts(new_names, restored.new_names)
        name = segment["name"]
        if name:
            name_warnings = []
            real = restore_filename(name, mapping, name_warnings)
            name = real if real else restore_prose(name, mapping).text
            for warning in name_warnings:
                if warning not in warnings:
                    warnings.append(warning)
        _warnings_from(restored, warnings, name or "code block")
        segments.append(
            {
                "type": "code",
                "lang": segment["lang"],
                "name": name,
                "code": restored.text,
            }
        )
    parts = []
    for segment in segments:
        if segment["type"] == "text":
            parts.append(segment["text"])
        else:
            parts.append("```%s\n%s\n```" % (segment["lang"], segment["code"]))
    return {
        "segments": segments,
        "text": "\n\n".join(parts),
        "new_names": new_names,
        "warnings": warnings,
    }


def _add_counts(target: dict, source: dict) -> None:
    """Adds NEW_ counts."""
    for name, count in (source or {}).items():
        target[name] = target.get(name, 0) + count


def _add_once(items: list, value) -> None:
    if value not in items:
        items.append(value)


def mention(numbers: list) -> str:
    """'mentioned in response 2' or 'mentioned in responses 1, 2 and 4'."""
    if len(numbers) == 1:
        return "mentioned in response %d" % numbers[0]
    texts = [str(n) for n in numbers]
    return "mentioned in responses %s and %s" % (", ".join(texts[:-1]), texts[-1])


def new_in_responses(chat, base=None) -> dict:
    """Pending NEW_ names of a chat: name -> [where it appears].

    base: those of the human blocks (new_names_pending), already with
    real file names. An AI block with a name adds its file (alias
    restored to the real name). If a NEW_ does not appear in any file
    (only in the text or in unnamed blocks), its only place is "mentioned
    in response N" (N counts the chat responses from 1). No duplicates;
    excludes those marked as named.
    """
    files = {name: list(places) for name, places in (base or {}).items()}
    order = list(files)
    mentions = {}
    number = 0
    for turn in chat.turns:
        if turn.role != "response":
            continue
        number += 1
        for segment in split_segments(turn.text):
            file = None
            source = segment.get("text") or segment.get("code") or ""
            if segment["type"] == "code" and segment["name"]:
                file = (restore_filename(segment["name"], chat.mapping)
                        or restore_prose(segment["name"], chat.mapping).text)
            for name in NEW_WORD_RE.findall(source):
                if name == "NEW_" or name in chat.resolved_new:
                    continue
                _add_once(order, name)
                if file:
                    _add_once(files.setdefault(name, []), file)
                else:
                    _add_once(mentions.setdefault(name, []), number)
    pending = {}
    for name in order:
        if files.get(name):
            pending[name] = files[name]
        else:
            pending[name] = [mention(mentions[name])]
    return pending
