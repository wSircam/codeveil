"""Read-only lines of a large text, for a virtualized ListView.

A multi-MB text in a QML TextArea/TextEdit is laid out whole on the GUI
thread (freezes and high memory). The snippet dialog shows large files
through this model instead: a ListView creates delegates only for the
visible rows, and a row's text is cut out of the whole text only when the
view asks for it. The model keeps one string and the start offset of each
line.

Roles: number (1-based line number, offset by the first line shown) and
text (the line without its newline).
"""

from __future__ import annotations

from PySide6.QtCore import Property, QAbstractListModel, QByteArray, QModelIndex, Qt, Signal

ROLE_NAMES = ("number", "text")
_FIRST_ROLE = int(Qt.ItemDataRole.UserRole) + 1


def line_starts(text: str) -> list:
    """Start offset of every line of text; a trailing newline does not open
    a line (the same count as ui_logic.attachments.count_lines)."""
    if not text:
        return []
    starts = [0]
    position = text.find("\n")
    while position >= 0:
        if position + 1 < len(text):
            starts.append(position + 1)
        position = text.find("\n", position + 1)
    return starts


class CodeLinesModel(QAbstractListModel):
    """Lines of one text (see the module docstring)."""

    countChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text = ""
        self._starts: list = []
        self._first = 1

    def roleNames(self) -> dict:
        return {
            _FIRST_ROLE + index: QByteArray(name.encode("ascii"))
            for index, name in enumerate(ROLE_NAMES)
        }

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._starts)

    def line(self, row: int) -> str:
        """Text of line `row` (0-based), cut out on demand."""
        start = self._starts[row]
        end = self._starts[row + 1] - 1 if row + 1 < len(self._starts) else len(self._text)
        if end > start and self._text[end - 1] == "\n":
            end -= 1
        return self._text[start:end]

    def data(self, index: QModelIndex, role: int = int(Qt.ItemDataRole.DisplayRole)):
        if not index.isValid() or not 0 <= index.row() < len(self._starts):
            return None
        offset = role - _FIRST_ROLE
        if offset == 0:
            return self._first + index.row()
        if offset == 1:
            return self.line(index.row())
        return None

    @Property(int, notify=countChanged)
    def count(self) -> int:
        return len(self._starts)

    def set_text(self, text: str, first_line: int = 1) -> None:
        """Shows text; its first line is numbered first_line (a range)."""
        self.beginResetModel()
        self._text = text or ""
        self._starts = line_starts(self._text)
        self._first = max(1, int(first_line or 1))
        self.endResetModel()
        self.countChanged.emit()

    def clear(self) -> None:
        self.set_text("")
