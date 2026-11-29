"""Entries of the open chat: user and AI messages and notices."""

from __future__ import annotations

from PySide6.QtCore import QAbstractListModel, QByteArray, QModelIndex, Qt

ROLE_NAMES = (
    "kind",
    "text",
    "model",
    "reasoning",
    "notices",
    "turn",
)
_FIRST_ROLE = int(Qt.ItemDataRole.UserRole) + 1


class TimelineModel(QAbstractListModel):
    """Entries of the open chat: user and AI messages and notices.

    Empty for now: only the role names are stubbed. The work package that
    owns this model fills in the data.
    """

    def roleNames(self) -> dict:
        return {
            _FIRST_ROLE + index: QByteArray(name.encode("ascii"))
            for index, name in enumerate(ROLE_NAMES)
        }

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0

    def data(self, index: QModelIndex, role: int = int(Qt.ItemDataRole.DisplayRole)):
        return None
