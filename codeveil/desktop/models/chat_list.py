"""Chats of the side menu (one instance for the active ones, one for the archived)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from PySide6.QtCore import QAbstractListModel, QByteArray, QModelIndex, Qt

ROLE_NAMES = (
    "chatId",
    "title",
    "isNew",
    "profile",
    "archived",
    "updatedAt",
    "archivedAt",
    "timeKey",
    "timeN",
)
_FIRST_ROLE = int(Qt.ItemDataRole.UserRole) + 1
_TIME_FORMAT = "%Y-%m-%dT%H:%M:%S"
# After this many days the list shows the date instead of "N days ago".
_RELATIVE_DAYS = 30


def relative_time(stamp: str, now: Optional[datetime] = None) -> tuple:
    """(dictionary key, n) of an UTC ISO stamp: ("desktop.sideMenu.time.minutes", 5).

    The key is "" (and n 0) when the stamp is unreadable or older than about
    a month: the view then shows the date itself.
    """
    try:
        moment = datetime.strptime(stamp or "", _TIME_FORMAT).replace(tzinfo=timezone.utc)
    except ValueError:
        return "", 0
    now = now or datetime.now(timezone.utc)
    seconds = max(0, int((now - moment).total_seconds()))
    if seconds < 60:
        return "desktop.sideMenu.time.now", 0
    if seconds < 3600:
        return "desktop.sideMenu.time.minutes", seconds // 60
    if seconds < 86400:
        return "desktop.sideMenu.time.hours", seconds // 3600
    days = seconds // 86400
    if days < _RELATIVE_DAYS:
        return "desktop.sideMenu.time.days", days
    return "", 0


class ChatListModel(QAbstractListModel):
    """Rows of one section of the chat list.

    Each row is a dict: chatId, title (literal text), isNew (show the translated
    "New chat" instead), profile (short visible name), archived, updatedAt,
    archivedAt. The roles timeKey and timeN are derived from updatedAt (or
    archivedAt for archived chats) every time they are read.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: list = []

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
        name = ROLE_NAMES[role - _FIRST_ROLE] if _FIRST_ROLE <= role < _FIRST_ROLE + len(ROLE_NAMES) else None
        if name is None:
            return None
        row = self._rows[index.row()]
        if name in ("timeKey", "timeN"):
            key, n = relative_time(row.get("updatedAt", ""))
            return key if name == "timeKey" else n
        return row.get(name, "")

    # -- data ---------------------------------------------------------------
    def set_rows(self, rows: list) -> None:
        self.beginResetModel()
        self._rows = [dict(row) for row in rows]
        self.endResetModel()

    def rows(self) -> list:
        return [dict(row) for row in self._rows]

    def refresh_times(self) -> None:
        """The relative times move with the clock: tell the views to re-read them."""
        if self._rows:
            first = _FIRST_ROLE + ROLE_NAMES.index("timeKey")
            self.dataChanged.emit(
                self.index(0), self.index(len(self._rows) - 1), [first, first + 1])
