"""The screenshot tour tool (tools/screenshot_tour.py) writes a PNG for one scene.

It runs in a subprocess: the tool owns the QGuiApplication and exits with
os._exit, and Qt allows a single application per process.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "screenshot_tour.py")

try:
    import PySide6  # noqa: F401
except ImportError:  # pragma: no cover - depends on the environment
    raise unittest.SkipTest("PySide6 is not installed")


class TestScreenshotTour(unittest.TestCase):
    def test_one_scene_writes_a_png(self):
        with tempfile.TemporaryDirectory() as out:
            env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
            result = subprocess.run(
                [sys.executable, TOOL, "--out", out, "--scene", "draft_guide",
                 "--lang", "en", "--theme", "dark"],
                capture_output=True, text=True, timeout=120, env=env, cwd=ROOT)
            self.assertEqual(result.returncode, 0, result.stderr)
            path = os.path.join(out, "draft_guide__en-dark.png")
            self.assertIn(path, result.stdout)
            self.assertTrue(os.path.isfile(path))
            with open(path, "rb") as handle:
                data = handle.read()
            self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertGreater(len(data), 5000)


if __name__ == "__main__":
    unittest.main()
