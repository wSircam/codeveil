"""Strict ASCII test: no byte above 127 anywhere in the repo."""

from __future__ import annotations

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCANNED_EXTENSIONS = {
    ".py", ".md", ".txt", ".html", ".js", ".css", ".json", ".kt", ".qml",
}
SKIPPED_DIR_NAMES = {"__pycache__", ".git", ".venv"}
# Spanish system instructions template: natural text with accents.
SKIPPED_FILES = {Path("codeveil/templates/system_api.es.md")}


class TestAscii(unittest.TestCase):
    """Every file in the repo contains only ASCII bytes."""

    def test_all_files_are_ascii(self) -> None:
        """No scanned file contains bytes above 127."""
        offenders: list[str] = []
        for file_path in sorted(REPO_ROOT.rglob("*")):
            if not file_path.is_file():
                continue
            if file_path.suffix not in SCANNED_EXTENSIONS:
                continue
            relative = file_path.relative_to(REPO_ROOT)
            if relative in SKIPPED_FILES:
                continue
            if any(part in SKIPPED_DIR_NAMES for part in relative.parts):
                continue
            data = file_path.read_bytes()
            if any(byte > 127 for byte in data):
                offenders.append(str(relative))
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
