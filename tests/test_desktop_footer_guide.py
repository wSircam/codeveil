"""Usage footer and start guide: the QML loads without warnings."""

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
    from tests.service_base import FakeProviderService, ServiceHome
    from tests.test_desktop_shell import gui_app, spin_until


def _find_guide(shell):
    from PySide6.QtCore import QObject

    return shell.window.findChild(QObject, "startGuide")


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestFooterGuideQml(FakeProviderService if HAVE_QT else unittest.TestCase):
    def _run(self, service, expect_guide):
        gui_app()
        from PySide6.QtCore import qInstallMessageHandler

        from codeveil.desktop.app import DesktopShell

        messages = []
        keep = []
        previous = qInstallMessageHandler(lambda mode, ctx, text: messages.append(text))
        try:
            mark = 0
            for language in ("en", "es"):
                shell = DesktopShell(language, service=service)
                keep.append(shell)
                self.assertTrue(shell.load(), shell.warnings)
                spin_until(lambda: False, 400)
                guide = _find_guide(shell)
                if expect_guide:
                    self.assertIsNotNone(guide, language)
                else:
                    self.assertIsNone(guide, language)
                live = messages[mark:]  # teardown noise after close() is not checked
                shell.close()
                self.assertEqual(shell.warnings, [], language)
                self.assertEqual([m for m in live if not m.startswith("QFontDatabase")], [])
                spin_until(lambda: False, 300)
                mark = len(messages)
        finally:
            qInstallMessageHandler(previous)

    def test_draft_shows_guide(self):
        self._run(self.service, True)


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestFooterNeedsSetup(ServiceHome if HAVE_QT else unittest.TestCase):
    def test_setup_needed_has_no_guide(self):
        TestFooterGuideQml._run(self, self.service, False)


if __name__ == "__main__":
    unittest.main()
