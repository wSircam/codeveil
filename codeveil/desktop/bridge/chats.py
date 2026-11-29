"""Chat list and chat actions (new, open, rename, archive, delete, context view)."""

from __future__ import annotations

from PySide6.QtCore import Property, QObject

from ..models.chat_list import ChatListModel


class ChatsBridge(QObject):
    """Chat list and chat actions (new, open, rename, archive, delete, context view).

Will expose: the chat list model (property model), the active and archived
sections, context view data, and slots for the chat actions. Owned by the
side menu work package."""

    def __init__(self, ctx=None, parent=None):
        super().__init__(parent)
        # BridgeContext: service, tasks, app_state, events (None in shell tests).
        self.ctx = ctx
        self._model = ChatListModel(self)

    @Property(QObject, constant=True)
    def model(self):
        return self._model
