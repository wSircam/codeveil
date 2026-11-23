"""Tests de la etapa 0: version del paquete y CLI."""

from __future__ import annotations

import io
import contextlib
import unittest
from unittest import mock

from ofuscador import VERSION
from ofuscador.__main__ import main


class TestVersion(unittest.TestCase):
    """La version declarada es la esperada y la CLI la imprime."""

    def test_version_value(self) -> None:
        """VERSION es 0.1.0."""
        self.assertEqual(VERSION, "0.1.0")

    def test_cli_version(self) -> None:
        """--version imprime la version y sale con codigo 0."""
        buffer = io.StringIO()
        with mock.patch("sys.stdout", buffer), mock.patch("sys.stderr", buffer):
            with self.assertRaises(SystemExit) as context:
                main(["--version"])
        self.assertEqual(context.exception.code, 0)
        self.assertIn("0.1.0", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
