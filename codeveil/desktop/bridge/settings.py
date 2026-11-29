"""Settings dialog data."""

from __future__ import annotations

from PySide6.QtCore import Property, QObject

from ..models.providers import ProvidersModel


class SettingsBridge(QObject):
    """Settings dialog data.

Will expose: the providers model (property providers), defaults, network,
retention, personal terms, appearance, and write-only API key slots.
Owned by the settings work package."""

    def __init__(self, ctx=None, parent=None):
        super().__init__(parent)
        # BridgeContext: service, tasks, app_state, events (None in shell tests).
        self.ctx = ctx
        self._providers = ProvidersModel(self)

    @Property(QObject, constant=True)
    def providers(self):
        return self._providers
