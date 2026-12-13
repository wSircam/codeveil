"""Automatic title of a new chat.

On the first send of a chat with `title_auto` (the UI draft), the send
calls AutoTitle.start right before the main call. That launches, in a
separate thread, another call to the same model, with the instruction
of templates/title_api.md and ONLY the human message already obfuscated
and the alias file names (never the code). The main response does not
wait for the title.

Safety: the title request goes through the same leak scan as the send
(if it gives errors, or the send was forced with leaks, no title is
requested). The received title is restored with restore_prose and
cleaned (one line, no quotes or markdown, cap of MAX_TITLE characters).

Application: the thread waits for the send to finish (finish(ok)); if
the send was not saved, it discards the title. If it was saved, under
the chat lock it reloads the chat and only sets the title if
`title_auto` is still True (renaming by hand sets it to False). The
tokens of the call, if the provider reports them, go
in meta["tokens_title"] of the first message and add to the chat total.

Local fallback: when no AI title is obtained (not requested because of
leaks, the call failed, or the answer cleans to an empty title), the chat
gets a local title instead of keeping the provisional one: the first
LOCAL_TITLE_WORDS words of the REAL message of the first send (the text
the user typed, as saved in the chat, never the obfuscated one), cleaned
like an AI title; with no message (files only), the real name of the
first file. It is built on this machine and never sent anywhere, so it
carries no leak risk. Same rules as the AI title: only if the send was
saved and `title_auto` is still True. No visible error; one info log line
with the reason (never the message or names).
"""

from __future__ import annotations

import dataclasses
import logging
import re
import threading

from .turns import _scan_written_text
from .chats import ChatError
from ..providers.client import ProviderError, call_full
from ..core.restore import restore_prose
from .template import load_api_title
from ..core.textproc import Report

MAX_TITLE = 60
MAX_TITLE_TOKENS = 64
# Caps of the local fallback title (it should read like a title, not a message).
LOCAL_TITLE_WORDS = 6
LOCAL_TITLE_CHARS = 48
ELLIPSIS = "\u2026"
# Cap on the wait for the send to finish (s); after that the title is discarded.
SEND_WAIT = 900
NO_MESSAGE_TITLE = "(no message; only files)"

_log = logging.getLogger(__name__)

PREFIX_RE = re.compile(r"^title\s*:\s*", re.IGNORECASE)
LIST_RE = re.compile(r"^(?:[-*+]|\d+[.)])\s+")
QUOTES = "\"'`" + "".join(map(chr, (0x201C, 0x201D, 0x2018, 0x2019, 0xAB, 0xBB)))


def _trim(line: str) -> str:
    """Cap of MAX_TITLE characters, cutting at a space if possible."""
    if len(line) <= MAX_TITLE:
        return line
    piece = line[: MAX_TITLE + 1]
    cut = piece.rsplit(" ", 1)[0] if " " in piece else ""
    return cut if len(cut) >= MAX_TITLE // 2 else line[:MAX_TITLE]


def clean_title(text: str, limit: bool = True) -> str:
    """First non-empty line, without markdown, quotes, "Title:" prefix or
    final punctuation; whitespace collapsed and, with `limit`, capped at
    MAX_TITLE."""
    lines = [l.strip() for l in (text or "").replace("\r", "\n").split("\n")]
    lines = [l for l in lines if l]
    if not lines:
        return ""
    line = lines[0].lstrip("#> \t")
    line = LIST_RE.sub("", line)
    line = line.replace("**", "").replace("`", "").replace("*", "")
    line = PREFIX_RE.sub("", line.strip())
    line = " ".join(line.strip().strip(QUOTES).split())
    line = line.rstrip(" .:;,")
    if limit:
        line = _trim(line)
    return line.rstrip(" .:;,").strip(QUOTES).strip()


def local_title(message: str, filename: str = "") -> str:
    """Local fallback title: the first LOCAL_TITLE_WORDS words (at most
    LOCAL_TITLE_CHARS characters) of the cleaned message, with an ellipsis
    when the message is cut, or the cleaned file name when there is no
    message; "" when both are empty."""
    words = clean_title(message, limit=False).split()
    if not words:
        return clean_title(filename)
    kept = []
    for word in words[:LOCAL_TITLE_WORDS]:
        if len(" ".join(kept + [word])) > LOCAL_TITLE_CHARS:
            break
        kept.append(word)
    line = " ".join(kept)
    if not line:  # a single very long word
        line = words[0][:LOCAL_TITLE_CHARS]
    if len(kept) < len(words):
        line = line.rstrip(" .:;,") + ELLIPSIS
    return line


def build_request(prompt_obf: str, files) -> tuple:
    """(system, messages) of the title request: the instruction and only
    the obfuscated message and the alias file names."""
    content = "Message:\n" + ((prompt_obf or "").strip() or NO_MESSAGE_TITLE)
    if files:
        content += "\n\nFiles: " + ", ".join(files)
    return load_api_title(), [{"role": "user", "content": content}]


class AutoTitle:
    """Automatic title request of a chat (see the module docstring)."""

    def __init__(self, store, lock, chat_id: str, on_usage=None):
        self.store = store
        self.lock = lock
        self.chat_id = chat_id
        # on_usage(provider, model, tokens): the title call's usage, reported
        # even when the send fails (the tokens were spent anyway).
        self.on_usage = on_usage
        self.thread = None
        # (system, messages) that went out, or None if not requested (tests).
        self.request = None
        self._done = threading.Event()
        self._ok = False

    def start(self, target, key, prompt_obf, files, work, message, report) -> bool:
        """Launches the title thread; True if it asks the model for the title.

        Without a request (leaks in the send or in the request) the thread
        still runs to turn `title_auto` off when the send is saved."""
        system, messages = build_request(prompt_obf, files)
        ask = not report.errors
        if ask:
            check = Report()
            check.plain_words_matching = list(report.plain_words_matching)
            text = system + "\n\n" + messages[0]["content"]
            _scan_written_text(text, work, message, check, Report())
            ask = not check.errors
        if ask:
            self.request = (system, messages)
            target = dataclasses.replace(
                target, max_tokens=MAX_TITLE_TOKENS, reasoning_effort="default")
        else:
            target = None
        self.thread = threading.Thread(
            target=self._run, args=(target, key, system, messages), daemon=True)
        self.thread.start()
        return ask

    def finish(self, ok: bool) -> None:
        """The send is over: ok=True if the chat was saved."""
        self._ok = bool(ok)
        self._done.set()

    def wait(self, timeout=None) -> None:
        """Waits for the thread (tests)."""
        if self.thread is not None:
            self.thread.join(timeout)

    def _run(self, target, key, system, messages) -> None:
        title_obf = usage = None
        failed = None  # reason of the local fallback, if already known
        if target is None:
            failed = "not requested because of leaks"
        else:
            try:
                title_obf, usage, _ = call_full(target, key, system, messages)
                if usage and self.on_usage is not None:
                    try:
                        self.on_usage(target.name, target.model, usage)
                    except Exception:  # never breaks the title
                        pass
            except ProviderError:
                failed = "the call failed"
            except Exception:  # never breaks the send or the app
                failed = "the call failed (unexpected error)"
        if not self._done.wait(SEND_WAIT) or not self._ok:
            return
        try:
            self._apply(title_obf, usage, failed)
        except (ChatError, OSError):
            _log.info("automatic title: could not be saved")

    def _apply(self, title_obf, usage, failed=None) -> None:
        """Under the chat lock: restored and clean title, or the local
        fallback title, if it is still pending (a manual rename does not
        get overwritten)."""
        with self.lock:
            chat = self.store.load(self.chat_id)
            if not chat.title_auto:
                return
            first = next((t for t in chat.turns if t.role == "message"), None)
            title = clean_title(restore_prose(title_obf or "", chat.mapping).text)
            if not title:
                _log.info("automatic title: %s; using the local title",
                          failed or "empty title")
                title = _local_title_of(chat, first)
            if title:
                chat.title = title
            if usage and first is not None:
                first.meta["tokens_title"] = dict(usage)
            chat.title_auto = False
            self.store.save(chat, touch=False)


def _local_title_of(chat, first) -> str:
    """Local fallback title of a saved chat: from the real text of its
    first message, or the real name of its first file."""
    message = first.text if first is not None else ""
    block = next((b for b in chat.blocks if not b.deleted), None)
    return local_title(message or "", block.filename_real if block is not None else "")
