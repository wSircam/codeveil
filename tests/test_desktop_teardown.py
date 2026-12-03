"""DesktopShell.close() must not emit QML errors while it tears down."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    import PySide6  # noqa: F401

    HAVE_QT = True
except ImportError:  # pragma: no cover
    HAVE_QT = False

if HAVE_QT:
    from tests.service_base import FakeProviderService
    from tests.test_desktop_shell import gui_app, spin_until


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestTeardown(FakeProviderService if HAVE_QT else unittest.TestCase):
    def test_close_is_silent(self):
        gui_app()
        from PySide6.QtCore import qInstallMessageHandler

        from codeveil.desktop.app import DesktopShell

        messages = []
        previous = qInstallMessageHandler(lambda mode, ctx, text: messages.append(text))
        try:
            chat = self.create_chat()
            shell = DesktopShell("en", service=self.service)
            self.assertTrue(shell.load(), shell.warnings)
            spin_until(lambda: False, 400)
            chats = shell.bridges["chats"]
            chats.newChat()
            spin_until(lambda: False, 300)
            chats.openChat(chat["id"])
            spin_until(lambda: False, 500)
            shell.close()
            spin_until(lambda: False, 300)
            shell.close()  # idempotent
            self.assertEqual(shell.warnings, [])
            self.assertEqual([m for m in messages if not m.startswith("QFontDatabase")], [])
        finally:
            qInstallMessageHandler(previous)


if __name__ == "__main__":
    unittest.main()
