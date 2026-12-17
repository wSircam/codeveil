"""Entries of the open chat: user and AI messages, plus the provisional
bubble and live response of a send in progress.

Every row is a plain dict built by the timeline bridge (see
``bridge.timeline.build_entries``). The model only stores them and tells
the view what changed: ``set_entries`` keeps the rows that did not change
(same dict), so a reload after a send only removes the provisional rows
and appends the new turns; expanded sections and the scroll position of
the old rows are kept.

Row keys (missing keys read as empty values):

    key        stable id of the row ("t<n>" for turns, "pending", "live")
    kind       "message" | "response" | "pending" | "live"
    text       user text (message, pending) or live plain text
    number     order of the response in the chat (Response N)
    modelName  model name of a response
    reasoning  reasoning text (response, live)
    notices    restoration warnings of a response (list of str)
    turn       turn number n (0 for provisional rows)
    parts      response body: [{"type": "rich", "html"}, {"type": "code",
               "lang", "name", "code"}]; html is always to_rich_text output
    summary    send summary of a message: {"key", "params"} or {"text"}
    fragments  labels of the fragments attached to a message (list of str)
    files      the same, one per file: [{"name", "sideKeys"}] (the two
               sides of a pull request file share one entry)
    prLink     pull request review: the link the user pasted ("" unknown)
    status     pending row: "sending" | "answering" | "failed"
    error      pending row when failed: {"key", "params", "verbatim"?, "retryable"}
    stage      pending row while sending: "waiting" | "thinking" | "writing"
    startedMs  pending row: when the send started (ms since the epoch)
    timing     response: its time note {"key", "params"} ({} when unknown)
"""

from __future__ import annotations

from PySide6.QtCore import Property, QAbstractListModel, QByteArray, QModelIndex, Qt, Signal

ROLE_NAMES = (
    "kind",
    "text",
    "modelName",
    "reasoning",
    "notices",
    "turn",
    "key",
    "number",
    "parts",
    "summary",
    "fragments",
    "prReview",
    "files",
    "prLink",
    "status",
    "error",
    "stage",
    "startedMs",
    "timing",
)
_FIRST_ROLE = int(Qt.ItemDataRole.UserRole) + 1
_DEFAULTS = {
    "kind": "", "text": "", "modelName": "", "reasoning": "", "notices": [],
    "turn": 0, "key": "", "number": 0, "parts": [], "summary": {},
    "fragments": [], "prReview": False, "files": [], "prLink": "", "status": "",
    "error": {}, "stage": "", "startedMs": 0.0, "timing": {},
}


class TimelineModel(QAbstractListModel):
    """Rows of the open chat (plain dicts, see the module docstring)."""

    countChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: list = []

    # -- Qt model API ---------------------------------------------------------
    def roleNames(self) -> dict:
        return {
            _FIRST_ROLE + index: QByteArray(name.encode("ascii"))
            for index, name in enumerate(ROLE_NAMES)
        }

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index: QModelIndex, role: int = int(Qt.ItemDataRole.DisplayRole)):
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        position = role - _FIRST_ROLE
        if not 0 <= position < len(ROLE_NAMES):
            return None
        name = ROLE_NAMES[position]
        return self._rows[index.row()].get(name, _DEFAULTS[name])

    @Property(int, notify=countChanged)
    def count(self) -> int:
        return len(self._rows)

    # -- Python API -------------------------------------------------------------
    @property
    def rows(self) -> list:
        """A copy of the rows (tests and the bridge)."""
        return list(self._rows)

    def index_of(self, key: str) -> int:
        for position, row in enumerate(self._rows):
            if row.get("key") == key:
                return position
        return -1

    def set_entries(self, rows: list) -> None:
        """Replaces the rows, touching only those that changed: the common
        prefix of equal rows stays, the rest is removed and inserted."""
        rows = list(rows)
        keep = 0
        while keep < len(self._rows) and keep < len(rows) and self._rows[keep] == rows[keep]:
            keep += 1
        before = len(self._rows)
        if keep < before:
            self.beginRemoveRows(QModelIndex(), keep, before - 1)
            del self._rows[keep:]
            self.endRemoveRows()
        if keep < len(rows):
            self.beginInsertRows(QModelIndex(), keep, len(rows) - 1)
            self._rows.extend(rows[keep:])
            self.endInsertRows()
        if len(self._rows) != before:
            self.countChanged.emit()

    def append(self, row: dict) -> None:
        position = len(self._rows)
        self.beginInsertRows(QModelIndex(), position, position)
        self._rows.append(dict(row))
        self.endInsertRows()
        self.countChanged.emit()

    def update(self, row_key: str, /, **changes) -> bool:
        """Merges changes into the row with that key. False if absent."""
        position = self.index_of(row_key)
        if position < 0:
            return False
        row = dict(self._rows[position])
        row.update(changes)
        self._rows[position] = row
        index = self.index(position, 0)
        self.dataChanged.emit(index, index)
        return True

    def remove(self, key: str) -> bool:
        position = self.index_of(key)
        if position < 0:
            return False
        self.beginRemoveRows(QModelIndex(), position, position)
        del self._rows[position]
        self.endRemoveRows()
        self.countChanged.emit()
        return True

    def clear(self) -> None:
        self.set_entries([])
