"""Providers and their models, as cards in Settings."""

from __future__ import annotations

from PySide6.QtCore import QAbstractListModel, QByteArray, QModelIndex, Qt

ROLE_NAMES = (
    "name",
    "type",
    "baseUrl",
    "models",
    "hasKey",
)
_FIRST_ROLE = int(Qt.ItemDataRole.UserRole) + 1


class ProvidersModel(QAbstractListModel):
    """Providers and their models, as cards in Settings.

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
