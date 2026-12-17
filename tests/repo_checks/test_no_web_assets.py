"""The package ships no web assets: the UI is the Qt Quick desktop app."""

import unittest
from pathlib import Path
from repo_paths import REPO_ROOT

PACKAGE = Path(REPO_ROOT) / "codeveil"
WEB_SUFFIXES = {".js", ".html", ".htm", ".css"}


class TestNoWebAssets(unittest.TestCase):
    def test_no_web_files_in_the_package(self):
        found = sorted(
            str(path.relative_to(PACKAGE))
            for path in PACKAGE.rglob("*")
            if path.is_file() and path.suffix.lower() in WEB_SUFFIXES
        )
        self.assertEqual(found, [])

    def test_no_web_folder(self):
        self.assertFalse((PACKAGE / "web").exists())


if __name__ == "__main__":
    unittest.main()
