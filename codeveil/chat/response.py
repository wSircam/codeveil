"""Free-form model response in API mode.

The response is stored OBFUSCATED in the turn and served RESTORED. There
is no strict format: it is split into text segments and code blocks
fenced with ``` (or ~~~). The text is restored with restore_prose and
each block with restore_code, using the lexer of the block language
(block_language: the user's stored choice, the tag ```swift, the
extension of the alias file name, the only language of the chat or a
lexer trial among the chat languages; otherwise plain text, never a
default language). NEW_ names are left as they are and listed as pending
naming.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .. import languages
from ..core.report import NEW_WORD_RE
from ..core.restore import DUP_MARKER_RE, restore_code, restore_filename, restore_prose

FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
# A line that only says "File: X" (with optional bold or backticks).
FILE_RE = re.compile(
    r"^\s*(?:\*\*)?file\s*:\s*(?:\*\*)?\s*`?([^`\s*]+(?: #\d+)?)`?\s*(?:\*\*)?\s*:?\s*$",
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


# Turn.meta key of the user's per-block language choices:
# {"<segment index>": {"language": id or "", "variant": id or ""}}.
BLOCK_LANGUAGES_KEY = "block_languages"

# Where the language of an AI block came from.
SOURCE_USER = "user"
SOURCE_TAG = "tag"
SOURCE_NAME = "name"
SOURCE_SINGLE = "single"
SOURCE_LEXER = "lexer"
SOURCE_NONE = "none"


def block_display_names(chat) -> dict:
    """Alias -> local display name of the non-deleted blocks with a label.

    Blocks with the same file name share the base alias and the AI tells
    them apart by the " #n" marker ("Cls1.kt", "Cls1.kt #2"); restoring the
    alias alone would give the same real name for both, so the answer shows
    the display name of the block instead ("groups/adapter/File.kt").
    A pull request side ("base/" or "head/" in front of the label) is left
    out: the answer shows the file's own folder, as the bubble does.
    """
    from .chats import display_name

    names = {}
    for record in chat.blocks:
        if not record.deleted and record.label and record.file_alias:
            label = record.label
            if not record.source and label.startswith(("base/", "head/")):
                label = label.partition("/")[2]
            names[record.file_alias] = display_name(record.filename_real, label)
    return names


def _prose_names(block_names: dict, mapping) -> dict:
    """Restored text of each labeled block alias -> its display name.

    restore_prose turns "Cls1.kt #2" into "File.kt #2": that text (the
    real name plus the marker of the alias) is what gets replaced."""
    names = {}
    for alias, display in block_names.items():
        marker = DUP_MARKER_RE.search(alias)
        real = restore_filename(alias, mapping)
        if real:
            names[real + (marker.group(0) if marker else "")] = display
    return names


def _show_block_names(text: str, names: dict) -> str:
    """Replaces the restored block names of the prose with their display
    names in one pass (a plain "File.kt" never eats the "File.kt #2" of
    another block, nor a name that is already a display name)."""
    if not names or not text:
        return text
    keys = sorted(names, key=len, reverse=True)
    pattern = re.compile(
        r"(?<![\w/.-])(%s)(?!\w)(?! #\d)" % "|".join(re.escape(key) for key in keys))
    return pattern.sub(lambda match: names[match.group(1)], text)


@dataclass
class BlockContext:
    """What the layered block language rule knows about the chat.

    units: unit keys of the chat (turns.chat_units); file_variants: real
    file name -> stored variant of the chat block; choices: the user's
    choices of the turn (Turn.meta["block_languages"]); block_names: block
    alias ("Cls1.kt #2") -> local display name ("stages/adapter/File.kt")
    of the blocks with a label (block_display_names). Without a context
    (live streaming) only the tag and the file name are used.
    """

    units: tuple = ()
    file_variants: dict = field(default_factory=dict)
    choices: dict = field(default_factory=dict)
    block_names: dict = field(default_factory=dict)

    @classmethod
    def for_chat(cls, chat, turn=None) -> "BlockContext":
        """Context of a chat (and of one response turn for its choices)."""
        from .turns import chat_units

        file_variants = {}
        for record in chat.blocks:
            if not record.deleted:
                file_variants.setdefault(record.filename_real, record.variant or "")
        choices = {}
        if turn is not None:
            stored = (turn.meta or {}).get(BLOCK_LANGUAGES_KEY)
            if isinstance(stored, dict):
                choices = stored
        return cls(tuple(chat_units(chat)), file_variants, choices,
                   block_display_names(chat))

    def languages(self) -> list:
        """Registered languages of the chat units, without repeats."""
        found = []
        for key in self.units:
            language = languages.by_id(languages.parse_unit(key)[0])
            if language is not None and language not in found:
                found.append(language)
        return found

    def choice(self, index):
        """Valid stored choice (language id or "", variant id or "") of a
        segment, or None."""
        if index is None:
            return None
        stored = self.choices.get(str(index))
        if not isinstance(stored, dict):
            return None
        language_id = stored.get("language")
        variant_id = stored.get("variant") or ""
        if not valid_choice(language_id, variant_id):
            return None
        return language_id, variant_id


def valid_choice(language_id, variant_id) -> bool:
    """True for "" (plain text, no variant) or a registered language with
    "" or one of its declared variants."""
    if not isinstance(language_id, str) or not isinstance(variant_id, str):
        return False
    if language_id == "":
        return variant_id == ""
    language = languages.by_id(language_id)
    if language is None or language.id != language_id:
        return False
    return variant_id == "" or language.variant(variant_id) is not None


@dataclass
class BlockLanguage:
    """Language of an AI block: ids ("" = plain text), where the language
    came from (SOURCE_*), whether the variant was auto-detected, and the
    restoration already computed by the lexer trial (if any)."""

    language: str = ""
    variant: str = ""
    source: str = SOURCE_NONE
    variant_auto: bool = False
    restored: object = None


def _lexer_trial(code: str, mapping, candidates: list):
    """(language, restored) of the clean candidate whose own restore path
    restores the most distinct known aliases; None on a tie, with no clean
    candidate or when every score is 0."""
    best = []
    best_score = 0
    for language in candidates:
        try:
            if language.parses_cleanly is not None and not language.parses_cleanly(code):
                continue
            restored = restore_code(code, mapping, language)
        except Exception:  # a lexer that fails on the text is no candidate
            continue
        score = len(restored.restored_aliases)
        if score > best_score:
            best, best_score = [(language, restored)], score
        elif score == best_score and score > 0:
            best.append((language, restored))
    return best[0] if len(best) == 1 else None


def _block_variant(language, real_name: str, code: str, context) -> tuple:
    """(variant, auto) of an AI block: the variant of the chat block with
    the same real file name, else detection on the obfuscated text (the
    markers survive obfuscation), else the generic variant."""
    if context is not None and real_name and real_name in context.file_variants:
        if languages.by_filename(real_name) is language:
            return context.file_variants[real_name], False
    detected = languages.detect_variant(language.id, code)
    return detected, bool(detected)


def block_language(lang: str, name: str, context=None, code: str = "",
                   index=None, mapping=None, real_name: str = "") -> BlockLanguage:
    """Language of a fenced AI block, first hit wins:

    0. the user's stored choice for this segment ("user"; "" = plain text);
    1. the fence tag ```swift ("tag");
    2. the extension of the block's file name ("name");
    3. the only language of the chat ("single");
    4. lexer trial among the chat languages ("lexer", see _lexer_trial);
    5. otherwise plain text ("none"): there is no default language.

    Layers 0, 3 and 4 need a context (BlockContext). The variant is for
    display only: restoration depends on the language.
    """
    if context is not None:
        chosen = context.choice(index)
        if chosen is not None:
            return BlockLanguage(chosen[0], chosen[1], SOURCE_USER)
    language = languages.by_fence_tag(lang)
    source = SOURCE_TAG
    restored = None
    if language is None and languages.extension(name):
        language = languages.by_filename(name)
        source = SOURCE_NAME
    if language is None and context is not None:
        candidates = context.languages()
        if len(candidates) == 1:
            language, source = candidates[0], SOURCE_SINGLE
        elif candidates and mapping is not None:
            winner = _lexer_trial(code, mapping, candidates)
            if winner is not None:
                (language, restored), source = winner, SOURCE_LEXER
    if language is None:
        return BlockLanguage()
    variant, auto = _block_variant(language, real_name, code, context)
    return BlockLanguage(language.id, variant, source, auto, restored)


def restore_block(segment: dict, index: int, mapping, context=None) -> tuple:
    """(code segment view, NEW_ counts, warnings) of one split code segment."""
    warnings = []
    name = segment["name"]
    real_name = restore_filename(name, mapping) if name else None
    # The " #n" marker of a repeated file name is not part of the extension.
    choice = block_language(segment["lang"], DUP_MARKER_RE.sub("", name or ""), context,
                            segment["code"], index, mapping, real_name or "")
    restored = choice.restored
    if restored is None:
        language = languages.by_id(choice.language) if choice.language else None
        restored = restore_code(segment["code"], mapping, language)
    display = context.block_names.get(name.strip()) if context is not None and name else None
    if display:
        name = display
    elif name:
        name_warnings = []
        real = restore_filename(name, mapping, name_warnings)
        name = real if real else restore_prose(name, mapping).text
        for warning in name_warnings:
            if warning not in warnings:
                warnings.append(warning)
    _warnings_from(restored, warnings, name or "code block")
    view = {
        "type": "code",
        "lang": segment["lang"],
        "name": name,
        "code": restored.text,
        "language": choice.language,
        "variant": choice.variant,
        "source": choice.source,
        "variant_auto": choice.variant_auto,
    }
    return view, restored.new_names, warnings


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


def restore_response(text: str, mapping, context=None) -> dict:
    """Restored response: segments, full text, NEW_ names seen and
    restoration warnings (unknown aliases, compounds, warnings).

    context (BlockContext) enables the chat-aware layers of
    block_language and the display names of blocks with a repeated file
    name; without it only the tag and the file name count."""
    segments = []
    new_names = {}
    warnings = []
    names = _prose_names(context.block_names, mapping) if context is not None else {}
    for index, segment in enumerate(split_segments(text)):
        if segment["type"] == "text":
            restored = restore_prose(segment["text"], mapping)
            segments.append({"type": "text", "text": _show_block_names(restored.text, names)})
            _add_counts(new_names, restored.new_names)
            _warnings_from(restored, warnings)
            continue
        view, counts, block_warnings = restore_block(segment, index, mapping, context)
        _add_counts(new_names, counts)
        for warning in block_warnings:
            if warning not in warnings:
                warnings.append(warning)
        segments.append(view)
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
    block_names = block_display_names(chat)
    number = 0
    for turn in chat.turns:
        if turn.role != "response":
            continue
        number += 1
        for segment in split_segments(turn.text):
            file = None
            source = segment.get("text") or segment.get("code") or ""
            if segment["type"] == "code" and segment["name"]:
                file = (block_names.get(segment["name"].strip())
                        or restore_filename(segment["name"], chat.mapping)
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
