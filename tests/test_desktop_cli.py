"""python -m codeveil (or desktop) without PySide6: install hint and exit code 2.

Needs no PySide6: the import failure is simulated.
"""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from codeveil.__main__ import main  # noqa: E402


class TestDesktopCommandWithoutPySide(unittest.TestCase):

    def test_missing_pyside_prints_hint_and_returns_2(self):
        # Without a subcommand and with "desktop": the same hint and code.
        for argv in (["desktop"], []):
            # None in sys.modules makes "import PySide6..." raise ImportError.
            blocked = {name: None for name in ("PySide6", "PySide6.QtCore")}
            for name in [n for n in sys.modules if n.startswith("codeveil.desktop")]:
                blocked[name] = sys.modules[name]
            err = io.StringIO()
            with mock.patch.dict(sys.modules, blocked), contextlib.redirect_stderr(err):
                for name in [n for n in blocked if n.startswith("codeveil.desktop")]:
                    sys.modules.pop(name, None)
                code = main(argv)
            self.assertEqual(code, 2, argv)
            self.assertIn('pip install "codeveil[desktop]"', err.getvalue(), argv)

    def test_desktop_is_a_known_subcommand(self):
        from codeveil.__main__ import build_parser

        self.assertEqual(build_parser().parse_args(["desktop"]).command, "desktop")


try:
    import PySide6  # noqa: F401
    HAS_PYSIDE = True
except ImportError:
    HAS_PYSIDE = False


@unittest.skipUnless(HAS_PYSIDE, "PySide6 is not installed")
class TestSelfTestKeyStorage(unittest.TestCase):
    """--self-test reports the key storage and never fails because of it.
    conftest.py installs an in-memory keychain (MemoryKeyring)."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="codeveil-test-")
        self.addCleanup(shutil.rmtree, self.home, True)

    def test_reports_the_keychain_backend_class(self):
        from codeveil.desktop.app import key_storage_report

        self.assertEqual(key_storage_report(self.home), "keychain: MemoryKeyring")
        # Only probes: no keys.json and no codeveil entry are created.
        self.assertFalse(os.path.exists(os.path.join(self.home, "keys.json")))

    def test_reports_the_file_fallback_without_a_keychain(self):
        import keyring_stub
        from codeveil.desktop.app import key_storage_report

        keyring_stub.install(None)
        self.assertEqual(key_storage_report(self.home), "keychain: none, file fallback")

    def test_reports_the_file_fallback_when_the_keychain_refuses(self):
        import keyring_stub
        from codeveil.desktop.app import key_storage_report

        keyring_stub.install().fail_set = True
        self.assertEqual(key_storage_report(self.home), "keychain: none, file fallback")

    def test_self_test_prints_the_key_storage_line(self):
        from codeveil.desktop import app

        out, err = io.StringIO(), io.StringIO()
        # A failing service stops the self-test before Qt starts; the key
        # storage line is printed first anyway.
        with mock.patch.dict(os.environ),                 mock.patch.object(app, "start_service", side_effect=RuntimeError),                 contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = app.self_test()
        self.assertEqual(code, 1)
        self.assertIn("self-test: keychain: MemoryKeyring", out.getvalue())


if __name__ == "__main__":
    unittest.main()
