"""Second launch hands over to the first: the running instance listens on a
local socket named after CODEVEIL_HOME; a second launch connects to it, asks
it to raise its window and exits. Every step is best effort: a failure only
means the caller falls back to telling the user that the app is running."""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

from PySide6.QtCore import QObject
from PySide6.QtGui import QWindow
from PySide6.QtNetwork import QLocalServer, QLocalSocket

MESSAGE = b"raise\n"
CONNECT_MS = 1000


def server_name(home) -> str:
    """Socket name: one per CODEVEIL_HOME (a short hash keeps it valid)."""
    digest = hashlib.sha1(str(Path(home).resolve()).lower().encode("utf-8")).hexdigest()[:16]
    return f"codeveil-{digest}"


def raise_window(window) -> None:
    """Brings a QQuickWindow to the front, restoring it when minimized."""
    if window is None:
        return
    window.show()
    if window.visibility() == QWindow.Visibility.Minimized:
        window.showNormal()
    window.raise_()
    window.requestActivate()


def request_raise(home) -> bool:
    """Asks the running instance to raise its window. True when it
    acknowledged; never raises."""
    try:
        if sys.platform == "win32":
            import ctypes

            ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY
    except Exception:  # noqa: BLE001 - best effort
        pass
    socket = None
    try:
        socket = QLocalSocket()
        socket.connectToServer(server_name(home))
        if not socket.waitForConnected(CONNECT_MS):
            return False
        socket.write(MESSAGE)
        socket.waitForBytesWritten(CONNECT_MS)
        socket.waitForReadyRead(CONNECT_MS)  # the ack; ignored when it never comes
        return True
    except Exception:  # noqa: BLE001 - best effort
        return False
    finally:
        if socket is not None:
            socket.abort()


class RaiseServer(QObject):
    """Listens for second launches and calls on_raise() for each."""

    def __init__(self, home, on_raise, parent=None):
        super().__init__(parent)
        self._on_raise = on_raise
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._accept)
        self._sockets = set()
        self.name = server_name(home)

    def start(self) -> bool:
        """True when listening. The instance lock is already held, so a
        leftover socket name belongs to a dead process and is removed."""
        QLocalServer.removeServer(self.name)
        return self._server.listen(self.name)

    def stop(self) -> None:
        """Stops listening and drops every open connection now, so no socket
        outlives the server or gets an event after it is gone."""
        self._server.close()
        for socket in list(self._sockets):
            self._drop(socket)

    def _accept(self) -> None:
        while self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            self._sockets.add(socket)
            socket.readyRead.connect(lambda s=socket: self._read(s))
            socket.disconnected.connect(lambda s=socket: self._drop(s))
            if socket.bytesAvailable():
                self._read(socket)

    def _drop(self, socket) -> None:
        if socket not in self._sockets:
            return
        self._sockets.discard(socket)
        try:
            socket.readyRead.disconnect()
            socket.disconnected.disconnect()
        except (RuntimeError, TypeError):
            pass
        socket.abort()
        socket.deleteLater()

    def _read(self, socket) -> None:
        if socket not in self._sockets:
            return
        data = bytes(socket.readAll())
        if MESSAGE.strip() not in data:
            return
        try:
            self._on_raise()
        except Exception:  # noqa: BLE001 - never break the app for a raise
            pass
        # Queued write: the event loop sends it; never block the GUI thread.
        socket.write(b"ok\n")
