"""Settings dialog data."""

from __future__ import annotations

from PySide6.QtCore import Property, QObject

from ..models.providers import ProvidersModel


class SettingsBridge(QObject):
    """Settings dialog data.

Will expose: the providers model (property providers), defaults, network,
retention, personal terms, appearance, and write-only API key slots.
Owned by the settings work package."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._providers = ProvidersModel(self)

    @Property(QObject, constant=True)
    def providers(self):
        return self._providers
