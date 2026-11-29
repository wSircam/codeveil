"""python -m codeveil desktop without PySide6: install hint and exit code 2.

Needs no PySide6: the import failure is simulated.
"""

from __future__ import annotations

import contextlib
import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from codeveil.__main__ import main  # noqa: E402


class TestDesktopCommandWithoutPySide(unittest.TestCase):

    def test_missing_pyside_prints_hint_and_returns_2(self):
        # None in sys.modules makes "import PySide6..." raise ImportError.
        blocked = {name: None for name in ("PySide6", "PySide6.QtCore")}
        for name in [n for n in sys.modules if n.startswith("codeveil.desktop")]:
            blocked[name] = sys.modules[name]
        err = io.StringIO()
        with mock.patch.dict(sys.modules, blocked), contextlib.redirect_stderr(err):
            for name in [n for n in blocked if n.startswith("codeveil.desktop")]:
                sys.modules.pop(name, None)
            code = main(["desktop"])
        self.assertEqual(code, 2)
        self.assertIn('pip install "codeveil[desktop]"', err.getvalue())

    def test_desktop_is_a_known_subcommand(self):
        from codeveil.__main__ import build_parser

        self.assertEqual(build_parser().parse_args(["desktop"]).command, "desktop")


if __name__ == "__main__":
    unittest.main()
