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

from PySide6.QtCore import QObject, QSettings, qInstallMessageHandler  # noqa: E402

from keyring_stub import drop_key  # noqa: E402
from codeveil.desktop.appstate import AppState  # noqa: E402
from codeveil.desktop.bridge.context import AppEvents, BridgeContext  # noqa: E402
from codeveil.desktop.bridge.startup import (  # noqa: E402
    StartupBridge,
    diagnosis_dict,
    keep_panels_saved,
    restore_app_state,
    restore_window,
    save_state,
)
from codeveil.desktop.bridge.tasks import TaskRunner  # noqa: E402
from codeveil.desktop.i18n import Translator  # noqa: E402
from service_base import FakeProviderService, ServiceHome  # noqa: E402
from test_desktop_settings import QmlCase  # noqa: E402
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


WINDOW_FIND = """
function inWindow(item, name) {
    if (item.objectName === name && item.visible) return item
    for (let i = 0; i < item.children.length; i++) {
        const f = inWindow(item.children[i], name); if (f) return f
    }
    return null
}
"""


class TestStartupQml(ServiceHome):
    """Main.qml with a fresh install: the empty state only covers the draft."""

    @classmethod
    def setUpClass(cls):
        gui_app()

    def _shell(self):
        from codeveil.desktop.app import DesktopShell

        shell = DesktopShell("en", service=self.service)
        self.assertTrue(shell.load(), shell.warnings)
        self.addCleanup(shell.close)
        return shell

    @staticmethod
    def _center(shell):
        for name in ("emptyState", "timeline"):
            if shell.window.findChild(QObject, name) is not None:
                return name
        return ""

    def test_empty_state_only_for_the_draft(self):
        shell = self._shell()
        startup = shell.bridges["startup"]
        self.assertTrue(spin_until(lambda: startup.needsSetup))
        self.assertTrue(startup.draftBlocked)
        self.assertTrue(spin_until(lambda: self._center(shell) == "emptyState"))
        shell.app_state.setOpenChatId("c1")
        self.assertTrue(startup.needsSetup)
        self.assertFalse(startup.draftBlocked)
        self.assertTrue(spin_until(lambda: self._center(shell) == "timeline"))
        shell.app_state.setOpenChatId("")
        self.assertTrue(spin_until(lambda: self._center(shell) == "emptyState"))

    def test_button_opens_a_new_provider_card(self):
        shell = self._shell()
        startup = shell.bridges["startup"]
        self.assertTrue(spin_until(lambda: startup.needsSetup))
        startup.openSettings()

        def adding():  # the card of a new provider has an empty name
            return shell.window.findChild(QObject, "card-message-") is not None

        self.assertTrue(spin_until(adding))
        self.assertEqual(shell.app_state.takeSettingsTarget(), {})


class TestSetupNoticeInComposer(QmlCase, ServiceHome):
    """A chat with history and no provider shows a notice with a button
    that opens Settings; a draft shows the empty state instead."""

    def test_notice_only_in_a_chat_with_history(self):
        chat = self.create_chat()
        self.open_window()
        startup = self.shell.bridges["startup"]
        self.assertTrue(spin_until(lambda: startup.needsSetup))
        find = WINDOW_FIND + "const b = inWindow(contentItem, 'setupNoticeButton'); return b !== null"
        spin_until(lambda: False, 300)
        self.assertFalse(self.js(find))  # the draft shows the empty state
        self.shell.app_state.setOpenChatId(chat["id"])
        self.assertTrue(self.wait_for(find))
        self.js(WINDOW_FIND + "inWindow(contentItem, 'setupNoticeButton').clicked()")
        self.assertTrue(self.shell.app_state.settingsOpen)


class TestStartupQmlMissingKey(QmlCase, FakeProviderService):

    def test_button_opens_the_provider_card_with_the_key_field(self):
        drop_key(self.home, "fake")
        self.open_window()
        startup = self.shell.bridges["startup"]
        self.assertTrue(spin_until(lambda: startup.diagnosis["kind"] == "no_key"))
        self.assertEqual(startup.diagnosis["target"]["provider"], "fake")
        startup.openSettings()
        self.assertTrue(self.wait_for("return find('key-field') !== null"))
        # The key field has the focus (its text input is the active item).
        self.assertTrue(self.wait_for("return find('key-field').input.activeFocus === true"))

    def test_focus_goes_to_the_empty_state_button_after_settings_closes(self):
        drop_key(self.home, "fake")
        self.open_window()
        startup = self.shell.bridges["startup"]
        self.assertTrue(spin_until(lambda: startup.needsSetup))
        self.open_settings(0)
        self.shell.app_state.closeSettings()
        self.assertTrue(self.wait_for(WINDOW_FIND + "const b = inWindow(contentItem, 'startup-action-button'); return b !== null && b.activeFocus"))


class TestSettingsTarget(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        gui_app()

    def test_target_is_taken_once_and_plain_open_clears_it(self):
        state = AppState(Translator("en"))
        state.openSettingsAt(0, {"section": "providers", "provider": "p", "key": True})
        self.assertTrue(state.settingsOpen)
        self.assertEqual(state.takeSettingsTarget()["provider"], "p")
        self.assertEqual(state.takeSettingsTarget(), {})
        state.openSettingsAt(0, {"provider": "p"})
        state.openSettings(-1)
        self.assertEqual(state.takeSettingsTarget(), {})

    def test_startup_target_names_the_provider(self):
        config = {"providers": [{"name": "p", "models": [{"id": "m"}], "key_configured": False}]}
        target = diagnosis_dict(config)["target"]
        self.assertEqual(target, {"section": "providers", "provider": "p", "key": True})
        config = {"providers": [{"name": "q", "models": []}]}
        target = diagnosis_dict(config)["target"]
        self.assertEqual((target["provider"], target["key"]), ("q", False))
        self.assertTrue(diagnosis_dict({"providers": []})["target"]["isNew"])

    def test_last_settings_tab_is_clamped_and_remembered(self):
        directory = tempfile.mkdtemp()
        settings = QSettings(os.path.join(directory, "s.ini"), QSettings.Format.IniFormat)
        first = AppState(Translator("en"))
        first.lastSettingsTab = 3
        first.lastSettingsTab = 99
        self.assertEqual(first.lastSettingsTab, 6)
        first.lastSettingsTab = 3

        class FakeWindow:
            def visibility(self):
                from PySide6.QtGui import QWindow
                return QWindow.Visibility.Maximized

        save_state(settings, FakeWindow(), first)
        second = AppState(Translator("en"))
        restore_app_state(settings, second)
        self.assertEqual(second.lastSettingsTab, 3)
        settings.setValue("ui/settingsTab", "junk")
        third = AppState(Translator("en"))
        restore_app_state(settings, third)
        self.assertEqual(third.lastSettingsTab, 0)

    def test_first_start_opens_with_the_context_panel_closed(self):
        directory = tempfile.mkdtemp()
        settings = QSettings(os.path.join(directory, "s.ini"), QSettings.Format.IniFormat)
        state = AppState(Translator("en"))
        restore_app_state(settings, state)
        self.assertFalse(state.panelOpen)

    def test_panels_are_saved_as_soon_as_they_change(self):
        # A session that never quits cleanly (killed) still keeps them.
        directory = tempfile.mkdtemp()
        settings = QSettings(os.path.join(directory, "s.ini"), QSettings.Format.IniFormat)
        state = AppState(Translator("en"))
        keep_panels_saved(settings, state)
        state.setPanelOpen(True)
        state.setPanelOpen(False)
        state.setSideMenuOpen(not state.sideMenuOpen)
        menu = state.sideMenuOpen
        again = AppState(Translator("en"))
        again.setPanelOpen(True)
        restore_app_state(QSettings(os.path.join(directory, "s.ini"),
                                    QSettings.Format.IniFormat), again)
        self.assertFalse(again.panelOpen)
        self.assertEqual(again.sideMenuOpen, menu)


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
        first.fileWindowSize = [1100, 700]
        first.fileWindowMaximized = True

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
        # The file window keeps the size the user dragged.
        self.assertEqual(second.fileWindowSize, [1100, 700])
        self.assertTrue(second.fileWindowMaximized)

    def test_garbage_settings_do_not_break_restore(self):
        settings = self._settings()
        settings.setValue("ui/panelWidth", "wide")
        settings.setValue("ui/theme", "neon")
        settings.setValue("ui/fileWindowSize", ["big", "x"])
        settings.setValue("window/geometry", "oops")
        state = AppState(Translator("en"))
        restore_app_state(settings, state)
        self.assertEqual(state.theme, "system")
        self.assertEqual(state.fileWindowSize, [0, 0])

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


class TestSectionStateRoundTrip(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        gui_app()

    def test_archived_and_section_flags_survive_restart(self):
        from codeveil.desktop.bridge.chats import ChatsBridge

        directory = tempfile.mkdtemp()
        settings = QSettings(os.path.join(directory, "s.ini"), QSettings.Format.IniFormat)

        class FakeWindow:
            def visibility(self):
                from PySide6.QtGui import QWindow
                return QWindow.Visibility.Maximized

        first = ChatsBridge(None)
        first.archivedExpanded = True
        first.openSection("archived")
        first.setUiFlag("context.fragments", False)
        first.setUiFlag("context.newPending", True)
        save_state(settings, FakeWindow(), AppState(Translator("en")), first)
        second = ChatsBridge(None)
        restore_app_state(settings, AppState(Translator("en")), second)
        self.assertTrue(second.archivedExpanded)
        self.assertEqual(second.section, "archived")
        self.assertFalse(second.uiFlag("context.fragments", True))
        self.assertTrue(second.uiFlag("context.newPending", False))
        self.assertTrue(second.uiFlag("other", True))

    def test_missing_or_junk_values_use_defaults(self):
        from codeveil.desktop.bridge.chats import ChatsBridge

        directory = tempfile.mkdtemp()
        settings = QSettings(os.path.join(directory, "s.ini"), QSettings.Format.IniFormat)
        settings.setValue("ui/archivedExpanded", "junk")
        settings.setValue("ui/section", "junk")
        chats = ChatsBridge(None)
        restore_app_state(settings, AppState(Translator("en")), chats)
        self.assertFalse(chats.archivedExpanded)
        self.assertEqual(chats.section, "chats")
        self.assertEqual(AppState(Translator("en")).defaultPanelWidth, 420)
