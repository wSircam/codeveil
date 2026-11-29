"""Conversation of the open chat."""

from __future__ import annotations

from PySide6.QtCore import Property, QObject

from ..models.timeline import TimelineModel


class TimelineBridge(QObject):
    """Conversation of the open chat.

Will expose: the timeline model (property model), title polling and the
archived notice. Owned by the timeline work package."""

    def __init__(self, ctx=None, parent=None):
        super().__init__(parent)
        # BridgeContext: service, tasks, app_state, events (None in shell tests).
        self.ctx = ctx
        self._model = TimelineModel(self)

    @Property(QObject, constant=True)
    def model(self):
        return self._model
