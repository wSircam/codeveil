"""Icon rail side column and the single title poller. Skips without PySide6."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    import PySide6  # noqa: F401
except ImportError:  # pragma: no cover - depends on the environment
    raise unittest.SkipTest("PySide6 is not installed")

from test_desktop_shell import gui_app, spin_until  # noqa: E402
from test_desktop_timeline import BridgeCase  # noqa: E402

from codeveil.desktop.bridge import timeline as timeline_module  # noqa: E402


class TestRailQml(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        gui_app()

    def test_rail_collapsed_and_expanded_load_without_warnings(self):
        from PySide6.QtCore import qInstallMessageHandler

        from codeveil.desktop.app import DesktopShell

        messages = []
        previous = qInstallMessageHandler(lambda mode, context, text: messages.append(text))
        try:
            for language in ("en", "es"):
                shell = DesktopShell(language)
                self.assertTrue(shell.load(), shell.warnings)
                for opened in (True, False, True, False):
                    shell.app_state.setSideMenuOpen(opened)
                    spin_until(lambda: False, 350)
                for theme in ("light", "dark", "system"):
                    shell.app_state.setTheme(theme)
                    spin_until(lambda: False, 100)
                self.assertEqual(shell.warnings, [], language)
                shell.close()
        finally:
            qInstallMessageHandler(previous)
        messages = [m for m in messages if not m.startswith("QFontDatabase")]
        self.assertEqual(messages, [])

    def test_in_window_menu_bar_is_gone(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        shell_dir = os.path.join(here, "codeveil", "desktop", "qml", "shell")
        self.assertFalse(os.path.exists(os.path.join(shell_dir, "AppMenuBar.qml")))


class TestSingleTitlePoller(BridgeCase):

    def test_only_one_chat_title_poll_runs(self):
        from codeveil.desktop.bridge.chats import ChatsBridge

        timeline_module.TITLE_INTERVAL_MS = 20
        self.addCleanup(setattr, timeline_module, "TITLE_INTERVAL_MS", 1500)
        self.service.config["auto_title"] = True
        chat = self.call(self.service.create_chat, {"goal": "g", "terms": []})
        chat_id = chat["id"]
        calls = []
        real = self.service.chat_title

        def counting(cid):
            calls.append(cid)
            return real(cid)

        self.service.chat_title = counting
        chats = ChatsBridge(self.ctx)
        self.app_state.setOpenChatId(chat_id)
        self.events.chatOpened.emit(chat_id)
        self.assertTrue(spin_until(lambda: not self.bridge.loading))
        self.assertTrue(spin_until(lambda: chats.current.get("chatId") == chat_id))
        self.events.sendFinished.emit(chat_id, {"ok": True, "chat_id": chat_id})
        self.assertTrue(spin_until(lambda: len(calls) >= 3))
        # Every call comes from the timeline poller: its attempt counter matches.
        self.assertIn(len(calls) - self.bridge._polls[chat_id], (0, 1))
        self.assertFalse(hasattr(chats, "_follow_title"))
        self.call(self.service.edit_chat, chat_id, {"title": "Book search", "goal": "g"})
        self.assertTrue(spin_until(lambda: self.bridge.titleText == "Book search"
                                   and not self.bridge.titleTyping))


if __name__ == "__main__":
    unittest.main()
