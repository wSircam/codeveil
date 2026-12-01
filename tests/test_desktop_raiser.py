"""Second launch asks the running instance to raise its window."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    import PySide6  # noqa: F401

    HAVE_QT = True
except ImportError:  # pragma: no cover
    HAVE_QT = False

if HAVE_QT:
    from tests.test_desktop_shell import gui_app, spin_until


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestRaiser(unittest.TestCase):
    def test_second_launch_raises_the_first_window(self):
        import threading

        from codeveil.desktop.raiser import RaiseServer, request_raise

        gui_app()
        with tempfile.TemporaryDirectory() as home:
            raised = []
            server = RaiseServer(home, lambda: raised.append(1))
            self.assertTrue(server.start())
            try:
                # The client blocks, so it runs in a thread while this one serves.
                result = []
                thread = threading.Thread(target=lambda: result.append(request_raise(home)))
                thread.start()
                spin_until(lambda: bool(raised) and bool(result), 8000)
                thread.join(5)
                self.assertEqual(raised, [1])
                self.assertEqual(result, [True])
            finally:
                server.stop()

    def test_no_running_instance_returns_false(self):
        from codeveil.desktop.raiser import request_raise

        gui_app()
        with tempfile.TemporaryDirectory() as home:
            self.assertFalse(request_raise(home))

    def test_same_home_same_name(self):
        from codeveil.desktop.raiser import server_name

        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            self.assertEqual(server_name(a), server_name(a))
            self.assertNotEqual(server_name(a), server_name(b))


if __name__ == "__main__":
    unittest.main()
