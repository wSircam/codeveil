"""Incremental restoration of a response that arrives live.

The model writes with aliases (Cls1, fn2, STR_3...) and the page must
only see real names. The streaming pieces can split an alias at any
point ("Cl" + "s1"), so restoration is not done piece by piece.

Decision (the simple and correct one): all the obfuscated text is
accumulated and, on every emission, the COMPLETE accumulated text is
restored again up to the last safe word boundary: the tail of word
characters ([A-Za-z0-9_], the same as WORD_RE in restore.py), which could
be the beginning of a still incomplete alias, is trimmed. This way no
split or obfuscated alias reaches the page, and the result matches that
of restoring the whole response (response.restore_response for the text,
with its code blocks; restore_prose for the reasoning). To avoid resending
everything each time, if the new text starts with what was already sent,
only the difference is sent ({"append": ...}); if not (for example a code
block that was closed), the full text is sent ({"full": ...}). Emissions
are spaced at least INTERVAL seconds apart so as not to restore on every
piece; flush() forces an emission and finish(), at the end of the stream,
also restores the last word.
"""

from __future__ import annotations

import re
import time

from .response import restore_response
from ..contract import PROGRESS_EVENTS
from ..core.restore import restore_prose

INTERVAL = 0.1
_WORD_TAIL = re.compile(r"[A-Za-z0-9_]+\Z")
# Progress event kinds (contract.LiveEvent values): "reasoning", "text".
KINDS = tuple(event.value for event in PROGRESS_EVENTS)


def safe_prefix(text: str) -> str:
    """The text without its last word if it can still keep growing."""
    tail = _WORD_TAIL.search(text)
    return text[:tail.start()] if tail else text


def restore_partial(kind: str, obfuscated: str, mapping) -> str:
    """Real text of a safe prefix of the response or the reasoning."""
    if kind == "text":
        return restore_response(obfuscated, mapping)["text"]
    return restore_prose(obfuscated, mapping).text


class LiveStream:
    """Receives obfuscated pieces (delta) and emits already restored text.

    emit(kind, data): kind "reasoning" or "text"; data is
    {"append": added} or {"full": full_text}.
    """

    def __init__(self, mapping, emit, clock=time.monotonic, interval=INTERVAL):
        self.mapping = mapping
        self.emit = emit
        self.clock = clock
        self.interval = interval
        self.raw = {kind: "" for kind in KINDS}
        self.sent = {kind: "" for kind in KINDS}
        self.dirty = set()
        self.last = None

    def delta(self, kind: str, piece: str) -> None:
        if kind not in KINDS or not piece:
            return
        self.raw[kind] += piece
        self.dirty.add(kind)
        if self.last is None or self.clock() - self.last >= self.interval:
            self.flush()

    def flush(self) -> None:
        for kind in KINDS:
            if kind in self.dirty:
                self._emit(kind)
        self.dirty.clear()
        self.last = self.clock()

    def finish(self) -> None:
        """End of the stream: there are no half aliases left, everything is emitted."""
        for kind in KINDS:
            self._emit(kind, complete=True)
        self.dirty.clear()

    def _emit(self, kind: str, complete: bool = False) -> None:
        raw = self.raw[kind]
        real = restore_partial(kind, raw if complete else safe_prefix(raw),
                               self.mapping)
        previous = self.sent[kind]
        if real == previous:
            return
        if real.startswith(previous):
            self.emit(kind, {"append": real[len(previous):]})
        else:
            self.emit(kind, {"full": real})
        self.sent[kind] = real
