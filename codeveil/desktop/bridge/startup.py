"""Startup diagnostics and the first-run state."""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal


class StartupBridge(QObject):
    """Startup diagnostics.

    Will expose: whether a provider, a model and an API key are configured
    (needsSetup), and the guided open of Settings. Owned by the startup and
    shell work package.
    """

    needsSetupChanged = Signal()

    def __init__(self, ctx=None, parent=None):
        super().__init__(parent)
        # BridgeContext: service, tasks, app_state, events (None in shell tests).
        self.ctx = ctx
        self._needs_setup = False

    @Property(bool, notify=needsSetupChanged)
    def needsSetup(self) -> bool:
        return self._needs_setup
