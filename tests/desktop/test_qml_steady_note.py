"""A note under a view switch keeps one height for every view, so switching
views does not move the content below it (the "how it was sent" note of a
code block's versions moved the code down when it appeared)."""

import os
import pathlib
import unittest
from repo_paths import REPO_ROOT

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlComponent, QQmlEngine  # noqa: E402

COMPONENTS = pathlib.Path(REPO_ROOT) / "codeveil" / "desktop" / "qml" / "components"

SOURCE = b"""
import QtQuick
SteadyNote {
    width: 120
    notes: ["Short.", "A much longer note that wraps over several lines at this width."]
}
"""


class TestSteadyNote(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def test_height_is_the_tallest_note_whatever_is_shown(self):
        engine = QQmlEngine()
        component = QQmlComponent(engine)
        component.setData(SOURCE, QUrl.fromLocalFile(str(COMPONENTS / "probe.qml")))
        note = component.create()
        self.assertIsNotNone(note, component.errors())
        heights = []
        for text in ("", "Short.", "A much longer note that wraps over several lines at this width."):
            note.setProperty("text", text)
            for _ in range(5):
                self.app.processEvents()
            heights.append(note.property("implicitHeight"))
        self.assertEqual(len(set(heights)), 1, heights)
        self.assertGreater(heights[0], 30)  # several lines, not one
        note.deleteLater()
        engine.deleteLater()


if __name__ == "__main__":
    unittest.main()
