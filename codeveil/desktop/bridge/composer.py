"""Message composer and sending."""

from __future__ import annotations

from PySide6.QtCore import Property, QObject

from ..models.attachments import AttachmentsModel


class ComposerBridge(QObject):
    """Message composer and sending.

Will expose: the attachments model (property attachments), model and
reasoning selectors, token usage, preview and send slots and the live
streaming signals. Owned by the composer work package."""

    def __init__(self, ctx=None, parent=None):
        super().__init__(parent)
        # BridgeContext: service, tasks, app_state, events (None in shell tests).
        self.ctx = ctx
        self._attachments = AttachmentsModel(self)

    @Property(QObject, constant=True)
    def attachments(self):
        return self._attachments
