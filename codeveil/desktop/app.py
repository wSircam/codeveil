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

Lifecycle: one instance per CODEVEIL_HOME (instance.InstanceLock), a local
diagnostic log (codeveil.configuration.logs), startup errors shown in a small dialog, and
a bounded wait for running tasks at exit.
"""

from __future__ import annotations

import os
import shutil
import sys
import time
import tempfile
from pathlib import Path

from PySide6.QtCore import (QCoreApplication, QEventLoop, QLocale, QMetaObject,
                            QObject, QTimer, QUrl)
from PySide6.QtGui import QGuiApplication, QWindow
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle

from .. import i18n as catalogs
from ..chat.chats import check_paths
from ..configuration.config import default_home, load_config
from ..errors import AppError, ErrorCode
from ..configuration.logs import log_event, log_exception, setup_logging, stop_logging
from ..service import start_service
from .appstate import AppState
from .bridge.chats import ChatsBridge
from .bridge.composer import ComposerBridge
from .bridge.context import AppEvents, BridgeContext
from .bridge.review import ReviewBridge
from .bridge.settings import SettingsBridge
from .bridge.startup import (
    StartupBridge, keep_panels_saved, make_settings, restore_app_state, restore_window,
    save_state)
from .bridge.tasks import TaskRunner
from .bridge.timeline import TimelineBridge
from .i18n import DEFAULT_LANGUAGE, Translator, available_languages
from .instance import InstanceLock
from .raiser import RaiseServer, raise_window, request_raise
from .winutil import set_dark_title_bar

QML_DIR = Path(__file__).resolve().parent / "qml"
APP_NAME = "codeveil"
# How long the app waits, windowless, for running tasks (a send waiting on
# the provider) at exit. After it the process exits and those results are lost.
SHUTDOWN_WAIT_MS = 5000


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
        # True once close() saw every task finish within its wait.
        self.idle = True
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

    def close(self, wait_ms: int = SHUTDOWN_WAIT_MS) -> bool:
        """Destroys QML first (no binding sees a dead bridge object, and the
        window goes away at once), after it stops delivering task results, and
        waits up to wait_ms for the running tasks. The task runner stays
        alive, owned by the shell, so a late worker never emits on a dead
        object. Returns True when every task finished. Idempotent."""
        if self.engine is None:
            return self.idle
        # Stop delivering task results first: a result handled while QML is
        # being destroyed below would reach half-deleted items (a crash seen
        # on macOS).
        self.tasks.shutdown()
        engine, self.engine = self.engine, None
        # Close open popups (Settings, dialogs) and hide the windows first:
        # destroying a window while a popup is still open crashed on macOS
        # and Windows.
        roots = engine.rootObjects()
        popups = [child for root in roots for child in root.findChildren(QObject)
                  if child.inherits("QQuickPopup") and child.property("visible")]
        for popup in popups:
            QMetaObject.invokeMethod(popup, "close")
        deadline = time.monotonic() + 1.0
        while any(popup.property("visible") for popup in popups) and time.monotonic() < deadline:
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 20)
        for root in roots:
            if isinstance(root, QWindow):
                root.hide()
        QCoreApplication.processEvents()
        # Delete the popups, then the windows, then the engine, each inside a
        # short real event loop: QML items die while the bridges and app state
        # they bind to are still alive. A popup destroyed inside the window's
        # destructor touched the dying window and crashed on macOS.
        all_popups = [child for root in roots for child in root.findChildren(QObject)
                      if child.inherits("QQuickPopup")]
        for popup in all_popups:
            popup.deleteLater()
        _drain_events()
        for root in engine.rootObjects():
            root.deleteLater()
        _drain_events()
        engine.deleteLater()
        _drain_events()
        del engine
        self.bridges.clear()
        self.idle = self.tasks.wait_for_done(wait_ms)
        if not self.idle:
            log_event("exit: tasks still running after %d ms, their results are dropped" % wait_ms)
        return self.idle


def _drain_events(ms: int = 50) -> None:
    """Runs a short nested event loop, so pending deferred deletes and the
    events they post are handled the way Qt expects."""
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


# -- messages before the window exists -----------------------------------------

def _catalog(language: str = None):
    """The i18n catalog for messages shown before the window exists: the
    remembered language, else the system language."""
    if language is None:
        try:
            language = make_settings(APP_NAME).value("ui/language") or None
        except Exception:  # noqa: BLE001 - the remembered state is optional
            language = None
    return catalogs.load_language(str(language) if language else system_language())


def error_text(catalog, error: BaseException) -> str:
    """Translated "could not start" message for a startup error."""
    code = error.code if isinstance(error, AppError) else ErrorCode.INTERNAL_ERROR
    detail = catalog.t("errors." + code)
    if detail == "errors." + code:
        detail = catalog.t("errors." + ErrorCode.INTERNAL_ERROR)
    return catalog.t("desktop.app.startFailed", {"error": detail})


def show_message(text: str, error: bool = True, argv=None) -> None:
    """Prints text to stderr and, on a real screen, also shows it in a small
    native dialog (the windowed exe has no visible stderr)."""
    print(text, file=sys.stderr)
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return
    if QCoreApplication.instance() is not None:
        return
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
    except ImportError:
        return
    app = QApplication(list(argv) if argv is not None else sys.argv[:1])
    icon = QMessageBox.Icon.Critical if error else QMessageBox.Icon.Information
    box = QMessageBox(icon, APP_NAME, text, QMessageBox.StandardButton.Ok)
    box.exec()
    del box
    del app


def _exit_now(code: int) -> None:
    """Tasks are still running (a send waiting on the provider): ending the
    interpreter normally would destroy Qt worker threads that still run
    Python code. Flush and leave at once; the in-flight results are lost."""
    stop_logging()
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None:
                stream.flush()
        except Exception:  # noqa: BLE001
            pass
    os._exit(code)


# -- entry points ----------------------------------------------------------------

def key_storage_report(home) -> str:
    """Where a key saved now would go, for --self-test: "keychain: <backend
    class>" or "keychain: none, file fallback". Only reports (never fails):
    the keychain probe writes and deletes one probe entry, keys.json is not
    created."""
    from ..providers import keystore

    try:
        if keystore.storage_kind(home) == keystore.KEYRING:
            backend = keystore._keyring_backend(home)
            return "keychain: %s" % type(backend).__name__
    except Exception as error:  # noqa: BLE001 - reported, not fatal
        return "keychain: none, file fallback (%s)" % type(error).__name__
    return "keychain: none, file fallback"


def ssl_report() -> str:
    """How many CA certificates HTTPS calls can use, for --self-test:
    "ssl: <n> CA certificates". 0 means every call to a provider fails."""
    import ssl

    try:
        count = ssl.create_default_context().cert_store_stats().get("x509_ca", 0)
    except Exception as error:  # noqa: BLE001 - reported, not fatal
        return "ssl: error (%s)" % type(error).__name__
    return "ssl: %d CA certificates" % count


def self_test(wait_ms: int = 500) -> int:
    """Hidden --self-test (release smoke test): loads Main.qml offscreen in a
    temporary CODEVEIL_HOME. 0 when the window loads without QML errors.
    Also reports the key storage (keychain backend or file fallback) and
    the CA certificates HTTPS can use; neither fails the test here (the
    release workflow checks the certificate count)."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    home = tempfile.mkdtemp(prefix="codeveil-selftest-")
    previous_home = os.environ.get("CODEVEIL_HOME")
    os.environ["CODEVEIL_HOME"] = home
    app = None
    try:
        print("self-test: " + key_storage_report(home), flush=True)
        print("self-test: " + ssl_report(), flush=True)
        try:
            service = start_service(home, allow_temp=True)
        except Exception as error:  # noqa: BLE001 - reported as a failure
            print("self-test: service failed (%s)" % type(error).__name__, file=sys.stderr)
            return 1
        if QCoreApplication.instance() is None:
            QQuickStyle.setStyle("Basic")
            app = QGuiApplication([APP_NAME])
        shell = DesktopShell(DEFAULT_LANGUAGE, service=service)
        loaded = shell.load()
        loop = QEventLoop()
        QTimer.singleShot(wait_ms, loop.quit)
        loop.exec()
        warnings = list(shell.warnings)
        shell.close()
    finally:
        if previous_home is None:
            os.environ.pop("CODEVEIL_HOME", None)
        else:
            os.environ["CODEVEIL_HOME"] = previous_home
        shutil.rmtree(home, ignore_errors=True)
    del app
    for message in warnings:
        print(message, file=sys.stderr)
    if not loaded or warnings:
        print("self-test: FAILED", file=sys.stderr)
        return 1
    print("self-test: OK")
    return 0


def run(argv=None) -> int:
    """Starts the desktop app and returns the exit code: 1 when
    CODEVEIL_HOME is in an unsafe place or the window cannot load, 0 when
    another instance already uses the same CODEVEIL_HOME."""
    home = default_home()
    try:
        check_paths(home, load_config(home).get("ai_root"))
    except Exception as error:  # noqa: BLE001 - shown to the user
        show_message(error_text(_catalog(), error), argv=argv)
        return 1
    lock = InstanceLock(home)
    try:
        acquired = lock.acquire()
    except OSError:
        show_message(error_text(_catalog(), AppError(
            ErrorCode.SETTINGS_WRITE_FAILED, "could not write to CODEVEIL_HOME")), argv=argv)
        return 1
    if not acquired:
        if _raise_running_instance(home, argv):
            return 0
        show_message(_catalog().t("desktop.app.alreadyRunning"), error=False, argv=argv)
        return 0
    try:
        return _run_locked(home, argv)
    finally:
        lock.release()
        stop_logging()


def _raise_running_instance(home, argv) -> bool:
    """Asks the running instance to raise its window. False when it could not
    be reached (the caller then tells the user the app is already running)."""
    try:
        app = QCoreApplication.instance() or QCoreApplication(
            list(argv) if argv is not None else sys.argv[:1])
        return request_raise(home)
    except Exception:  # noqa: BLE001 - best effort
        return False


def _run_locked(home, argv) -> int:
    setup_logging(home)
    try:
        service = start_service(home)
    except Exception as error:  # noqa: BLE001 - shown to the user
        log_exception(error, "startup")
        show_message(error_text(_catalog(), error), argv=argv)
        return 1
    QQuickStyle.setStyle("Basic")  # no native look: every control is styled in QML
    app = QGuiApplication(list(argv) if argv is not None else sys.argv)

    shell = DesktopShell(service=service)
    remembered = make_settings(APP_NAME)
    restore_app_state(remembered, shell.app_state, shell.bridges.get("chats"))
    keep_panels_saved(remembered, shell.app_state)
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

    raiser = RaiseServer(home, lambda: raise_window(shell.window), app)
    raiser.start()  # best effort: without it a second launch only shows a message
    app.aboutToQuit.connect(raiser.stop)
    app.aboutToQuit.connect(finish)
    code = app.exec()
    if not shell.close():
        _exit_now(code)
    return code
