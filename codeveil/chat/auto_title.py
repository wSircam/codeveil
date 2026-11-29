"""Automatic title of a new chat.

On the first send of a chat with `title_auto` (the page draft), the send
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
`title_auto` is still True (renaming by hand sets it to False). Failure,
timeout or empty title: the chat keeps the provisional title, with no
visible error. The tokens of the call, if the provider reports them, go
in meta["tokens_title"] of the first message and add to the chat total.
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


def clean_title(text: str) -> str:
    """First non-empty line, without markdown, quotes, "Title:" prefix or
    final punctuation; whitespace collapsed and capped at MAX_TITLE."""
    lines = [l.strip() for l in (text or "").replace("\r", "\n").split("\n")]
    lines = [l for l in lines if l]
    if not lines:
        return ""
    line = lines[0].lstrip("#> \t")
    line = LIST_RE.sub("", line)
    line = line.replace("**", "").replace("`", "").replace("*", "")
    line = PREFIX_RE.sub("", line.strip())
    line = " ".join(line.strip().strip(QUOTES).split())
    line = _trim(line.rstrip(" .:;,"))
    return line.rstrip(" .:;,").strip(QUOTES).strip()


def build_request(prompt_obf: str, files) -> tuple:
    """(system, messages) of the title request: the instruction and only
    the obfuscated message and the alias file names."""
    content = "Message:\n" + ((prompt_obf or "").strip() or NO_MESSAGE_TITLE)
    if files:
        content += "\n\nFiles: " + ", ".join(files)
    return load_api_title(), [{"role": "user", "content": content}]


class AutoTitle:
    """Automatic title request of a chat (see the module docstring)."""

    def __init__(self, store, lock, chat_id: str):
        self.store = store
        self.lock = lock
        self.chat_id = chat_id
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
        if target is not None:
            try:
                title_obf, usage, _ = call_full(target, key, system, messages)
            except ProviderError:
                _log.info("automatic title: the call failed")
            except Exception:  # never breaks the send or the server
                _log.info("automatic title: unexpected error")
        if not self._done.wait(SEND_WAIT) or not self._ok:
            return
        try:
            self._apply(title_obf, usage)
        except (ChatError, OSError):
            _log.info("automatic title: could not be saved")

    def _apply(self, title_obf, usage) -> None:
        """Under the chat lock: restored and clean title, if it is still
        pending (a manual rename does not get overwritten)."""
        with self.lock:
            chat = self.store.load(self.chat_id)
            if not chat.title_auto:
                return
            title = clean_title(restore_prose(title_obf or "", chat.mapping).text)
            if title:
                chat.title = title
            first = next((t for t in chat.turns if t.role == "message"), None)
            if usage and first is not None:
                first.meta["tokens_title"] = dict(usage)
            chat.title_auto = False
            self.store.save(chat, touch=False)
