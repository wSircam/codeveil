"""Tests for the package version and the CLI."""

from __future__ import annotations

import io
import contextlib
import unittest
from unittest import mock

from codeveil import VERSION
from codeveil.__main__ import main


class TestVersion(unittest.TestCase):
    """The declared version is the expected one and the CLI prints it."""

    def test_version_value(self) -> None:
        """VERSION is 0.1.5."""
        self.assertEqual(VERSION, "0.1.5")

    def test_cli_version(self) -> None:
        """--version prints the version and exits with code 0."""
        buffer = io.StringIO()
        with mock.patch("sys.stdout", buffer), mock.patch("sys.stderr", buffer):
            with self.assertRaises(SystemExit) as context:
                main(["--version"])
        self.assertEqual(context.exception.code, 0)
        self.assertIn("0.1.5", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
