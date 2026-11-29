"""Startup diagnostics, the menu bar glue and the remembered window state."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    import PySide6  # noqa: F401
except ImportError:  # pragma: no cover - depends on the environment
    raise unittest.SkipTest("PySide6 is not installed")

from PySide6.QtCore import QSettings, qInstallMessageHandler  # noqa: E402

from codeveil.desktop.appstate import AppState  # noqa: E402
from codeveil.desktop.bridge.context import AppEvents, BridgeContext  # noqa: E402
from codeveil.desktop.bridge.startup import (  # noqa: E402
    StartupBridge,
    diagnosis_dict,
    restore_app_state,
    restore_window,
    save_state,
)
from codeveil.desktop.bridge.tasks import TaskRunner  # noqa: E402
from codeveil.desktop.i18n import Translator  # noqa: E402
from service_base import FakeProviderService, ServiceHome  # noqa: E402
from test_desktop_shell import gui_app, spin_until  # noqa: E402


class TestDiagnosisDict(unittest.TestCase):

    def test_no_providers_points_to_the_providers_tab(self):
        result = diagnosis_dict({"providers": []})
        self.assertFalse(result["ready"])
        self.assertEqual(result["kind"], "no_providers")
        self.assertEqual(result["title"]["key"], "startup.noProvidersTitle")
        self.assertEqual(result["settingsTab"], 0)

    def test_missing_key_names_the_provider(self):
        config = {"providers": [{"name": "p", "models": [{"id": "m"}], "key_configured": False}]}
        result = diagnosis_dict(config)
        self.assertEqual(result["kind"], "no_key")
        self.assertEqual(result["title"]["params"], {"provider": "p"})
        self.assertTrue(result["target"]["key"])

    def test_ready_has_no_messages(self):
        result = diagnosis_dict(None)
        self.assertTrue(result["ready"])
        self.assertIsNone(result["title"])


def make_bridge(service):
    state = AppState(Translator("en"))
    ctx = BridgeContext(service, TaskRunner(), state, AppEvents())
    return StartupBridge(ctx), ctx


class TestStartupBridgeFreshInstall(ServiceHome):

    @classmethod
    def setUpClass(cls):
        gui_app()

    def test_fresh_install_needs_setup_and_opens_settings(self):
        bridge, ctx = make_bridge(self.service)
        self.assertTrue(spin_until(lambda: bridge.needsSetup))
        self.assertEqual(bridge.diagnosis["kind"], "no_providers")
        bridge.openSettings()
        self.assertTrue(ctx.app_state.settingsOpen)
        self.assertEqual(ctx.app_state.settingsTab, 0)


class TestStartupBridgeConfigured(FakeProviderService):

    @classmethod
    def setUpClass(cls):
        gui_app()

    def test_ready_and_shows_the_guide_for_a_draft(self):
        bridge, ctx = make_bridge(self.service)
        spin_until(lambda: False, 300)
        self.assertFalse(bridge.needsSetup)
        self.assertTrue(bridge.showGuide)
        ctx.app_state.setOpenChatId("c1")
        self.assertFalse(bridge.showGuide)
        self.assertEqual(len(bridge.guideSteps), 3)

    def test_settings_changed_recomputes_the_diagnosis(self):
        bridge, ctx = make_bridge(self.service)
        spin_until(lambda: False, 300)
        changes = []
        bridge.needsSetupChanged.connect(lambda: changes.append(bridge.needsSetup))
        self.service.config["providers"] = []
        ctx.events.settingsChanged.emit()
        self.assertTrue(spin_until(lambda: bridge.needsSetup))
        self.assertEqual(changes, [True])


class TestWindowState(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        gui_app()

    def _settings(self):
        directory = tempfile.mkdtemp()
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, directory)
        return QSettings(os.path.join(directory, "state.ini"), QSettings.Format.IniFormat)

    def test_ui_state_round_trips(self):
        settings = self._settings()
        first = AppState(Translator("en"))
        first.setSideMenuOpen(False)
        first.setPanelOpen(True)
        first.panelWidth = 555
        first.setTheme("dark")
        first.setLanguage("es")

        class FakeWindow:
            def visibility(self):
                from PySide6.QtGui import QWindow
                return QWindow.Visibility.Maximized

        save_state(settings, FakeWindow(), first)
        second = AppState(Translator("en"))
        restore_app_state(settings, second)
        self.assertFalse(second.sideMenuOpen)
        self.assertTrue(second.panelOpen)
        self.assertEqual(second.panelWidth, 555)
        self.assertEqual(second.theme, "dark")
        self.assertEqual(second.language, "es")

    def test_garbage_settings_do_not_break_restore(self):
        settings = self._settings()
        settings.setValue("ui/panelWidth", "wide")
        settings.setValue("ui/theme", "neon")
        settings.setValue("window/geometry", "oops")
        state = AppState(Translator("en"))
        restore_app_state(settings, state)
        self.assertEqual(state.theme, "system")

        class Window:
            def setGeometry(self, rect):
                raise AssertionError("must not be called")

        restore_window(settings, Window())


class TestShellQml(unittest.TestCase):

    def test_shell_loads_without_menu_bar_or_warnings(self):
        gui_app()
        from codeveil.desktop.app import DesktopShell

        messages = []
        previous = qInstallMessageHandler(lambda mode, context, text: messages.append(text))
        try:
            shell = DesktopShell("en")
            loaded = shell.load()
            spin_until(lambda: False, 300)
            menu_bar = shell.window.property("menuBar")
            shell.app_state.setTheme("dark")
            spin_until(lambda: False, 200)
            shell.close()
        finally:
            qInstallMessageHandler(previous)
        messages = [m for m in messages if not m.startswith("QFontDatabase")]
        self.assertTrue(loaded, shell.warnings)
        self.assertIsNone(menu_bar)
        self.assertEqual(shell.warnings, [])
        self.assertEqual(messages, [])


if __name__ == "__main__":
    unittest.main()
