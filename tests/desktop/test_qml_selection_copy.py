"""Chat text that does not take the focus on a click must take it once the
user selects part of it, or Ctrl+C has nowhere to go (a partial selection
in a response's code block could not be copied)."""

import pathlib
import re
import unittest
from repo_paths import REPO_ROOT

QML = pathlib.Path(REPO_ROOT) / "codeveil" / "desktop" / "qml"


class TestSelectionTakesFocus(unittest.TestCase):

    def test_every_unfocused_text_takes_the_focus_on_a_selection(self):
        checked = 0
        for path in sorted(QML.rglob("*.qml")):
            text = path.read_text(encoding="utf-8")
            for match in re.finditer(r"^( *)activeFocusOnPress: false$", text, re.M):
                block = text[match.end():match.end() + 400]
                with self.subTest(file=path.name):
                    self.assertRegex(block, r"onSelectedTextChanged: .*forceActiveFocus")
                checked += 1
        self.assertGreater(checked, 0)


if __name__ == "__main__":
    unittest.main()
