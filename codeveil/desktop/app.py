"""Entry point of the desktop app: python -m codeveil desktop.

Creates the application, the QML engine and the context properties that
every screen can use. Frozen after the shell work package: screens get their
data from the bridge objects, not from changes here.

Context properties:
    appState  AppState    openChatId, panelOpen, sideMenuOpen, theme, language, ...
    i18n      Translator  tr(key, params) and language
    chats     ChatsBridge       timeline  TimelineBridge
    composer  ComposerBridge    review    ReviewBridge
    settings  SettingsBridge    startup   StartupBridge
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QLocale, QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle

from ..chat.chats import ChatError
from ..service import start_service
from .appstate import AppState
from .bridge.chats import ChatsBridge
from .bridge.composer import ComposerBridge
from .bridge.context import AppEvents, BridgeContext
from .bridge.review import ReviewBridge
from .bridge.settings import SettingsBridge
from .bridge.startup import (
    StartupBridge, make_settings, restore_app_state, restore_window, save_state)
from .bridge.tasks import TaskRunner
from .bridge.timeline import TimelineBridge
from .i18n import DEFAULT_LANGUAGE, Translator, available_languages
from .winutil import set_dark_title_bar

QML_DIR = Path(__file__).resolve().parent / "qml"
APP_NAME = "codeveil"


def system_language() -> str:
    """Language code of the OS when a dictionary exists for it, else English."""
    code = QLocale.system().name().split("_")[0].lower()
    return code if code in available_languages() else DEFAULT_LANGUAGE


class DesktopShell:
    """The engine plus every object registered for QML. Keeps them alive."""

    def __init__(self, language: str = None, service=None):
        QGuiApplication.setApplicationName(APP_NAME)
        # codeveil.service.CodeveilService the bridges call (None in tests).
        self.service = service
        self.translator = Translator(language or system_language())
        self.app_state = AppState(self.translator)
        self.tasks = TaskRunner()
        self.events = AppEvents()
        ctx = BridgeContext(service, self.tasks, self.app_state, self.events)
        self.bridges = {
            "chats": ChatsBridge(ctx),
            "timeline": TimelineBridge(ctx),
            "composer": ComposerBridge(ctx),
            "review": ReviewBridge(ctx),
            "settings": SettingsBridge(ctx),
            "startup": StartupBridge(ctx),
        }
        self.warnings = []
        self.engine = QQmlApplicationEngine()
        self.engine.warnings.connect(self._collect_warnings)
        self.engine.addImportPath(str(QML_DIR))
        context = self.engine.rootContext()
        context.setContextProperty("appState", self.app_state)
        context.setContextProperty("i18n", self.translator)
        context.setContextProperty("events", self.events)
        for name, bridge in self.bridges.items():
            context.setContextProperty(name, bridge)

    def _collect_warnings(self, errors) -> None:
        self.warnings.extend(error.toString() for error in errors)

    def load(self) -> bool:
        """Loads Main.qml. True when the window exists."""
        self.engine.load(QUrl.fromLocalFile(str(QML_DIR / "Main.qml")))
        return bool(self.engine.rootObjects())

    @property
    def window(self):
        if self.engine is None:
            return None
        roots = self.engine.rootObjects()
        return roots[0] if roots else None

    def apply_title_bar(self) -> None:
        """Dark or light title bar to match the theme (Windows only)."""
        window = self.window
        if window is not None:
            set_dark_title_bar(int(window.winId()), self.app_state.dark)

    def close(self) -> None:
        """Destroys QML first so no binding sees a dead bridge object."""
        if self.engine is None:
            return
        self.tasks.wait_for_done(2000)
        engine, self.engine = self.engine, None
        for root in engine.rootObjects():
            root.deleteLater()
        engine.deleteLater()
        # Run the deferred deletes now: QML items die while the bridges and
        # app state they bind to are still alive.
        for _ in range(3):
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            QCoreApplication.processEvents()
        del engine
        self.bridges.clear()


def run(argv=None) -> int:
    """Starts the desktop app and returns the exit code (1 when
    CODEVEIL_HOME is in an unsafe place or the window cannot load)."""
    try:
        service = start_service()
    except ChatError as error:
        print("CODEVEIL_HOME error: %s" % error, file=sys.stderr)
        return 1
    QQuickStyle.setStyle("Basic")  # no native look: every control is styled in QML
    app = QGuiApplication(list(argv) if argv is not None else sys.argv)

    shell = DesktopShell(service=service)
    remembered = make_settings(APP_NAME)
    restore_app_state(remembered, shell.app_state, shell.bridges.get("chats"))
    if not shell.load():
        for message in shell.warnings:
            print(message, file=sys.stderr)
        return 1
    shell.app_state.darkChanged.connect(shell.apply_title_bar)
    QTimer.singleShot(0, shell.apply_title_bar)
    restore_window(remembered, shell.window)

    def finish() -> None:
        # Save the window first, then tear down the QML tree while the
        # bridges are still alive.
        if shell.window is not None:
            save_state(remembered, shell.window, shell.app_state, shell.bridges.get("chats"))
        shell.close()

    app.aboutToQuit.connect(finish)
    code = app.exec()
    shell.close()
    return code
