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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Second launch: a QCoreApplication (as in app._raise_running_instance) and
# request_raise; the exit code is 0 when the running instance answered.
CLIENT = "; ".join((
    "import sys",
    "from PySide6.QtCore import QCoreApplication",
    "from codeveil.desktop.raiser import request_raise",
    "app = QCoreApplication(sys.argv[:1])",
    "sys.exit(0 if request_raise(sys.argv[1]) else 1)",
))


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestRaiser(unittest.TestCase):
    def test_second_launch_raises_the_first_window(self):
        import subprocess

        from codeveil.desktop.raiser import RaiseServer

        gui_app()
        with tempfile.TemporaryDirectory() as home:
            raised = []
            server = RaiseServer(home, lambda: raised.append(1))
            self.assertTrue(server.start())
            try:
                # A real second process, as in a second launch. The client
                # blocks, so this process keeps serving while it runs.
                proc = subprocess.Popen([sys.executable, "-c", CLIENT, home], cwd=ROOT)
                try:
                    spin_until(lambda: proc.poll() is not None, 20000)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait(10)
                self.assertEqual(raised, [1])
                self.assertEqual(proc.returncode, 0)
            finally:
                server.stop()
                spin_until(lambda: False, 50)  # run the deferred socket deletes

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
