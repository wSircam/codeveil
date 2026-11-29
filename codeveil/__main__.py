"""Startup CLI: --version, --help, the desktop app and check-allowlist.

Without a subcommand (or with the desktop subcommand) it opens the
desktop app, which needs the optional PySide6 dependency
(pip install "codeveil[desktop]").
"""

from __future__ import annotations

import argparse
import sys

from . import VERSION
from .core.checks import check_allowlist


def build_parser() -> "argparse.ArgumentParser":
    """Builds the CLI argument parser with subcommands."""
    parser = argparse.ArgumentParser(
        prog="codeveil",
        description="Obfuscates code so it can be shared with an AI.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="codeveil " + VERSION,
    )
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser(
        "desktop",
        help="Starts the desktop app (also the default mode; needs: "
        "pip install \"codeveil[desktop]\").",
    )
    subparsers.add_parser(
        "check-allowlist",
        help="Validates the format of the data/ lists.",
    )
    return parser


def _run_check_allowlist() -> int:
    """Runs check_allowlist and prints the result. Never raises."""
    try:
        problems = check_allowlist()
    except Exception:  # noqa: BLE001 - the CLI never raises
        print("check-allowlist: unexpected error")
        return 1
    if not problems:
        print("check-allowlist: OK")
        return 0
    for problem in problems:
        print(problem)
    return 1


def _run_desktop() -> int:
    """Starts the desktop app; PySide6 is optional and imported lazily."""
    try:
        from .desktop.app import run
    except ImportError as error:
        if "PySide6" not in str(error) and getattr(error, "name", "") != "PySide6":
            raise
        print(
            "The desktop app needs PySide6. Install it with:\n"
            '    pip install "codeveil[desktop]"',
            file=sys.stderr,
        )
        return 2
    return run()


def main(argv=None) -> int:
    """CLI entry point. Returns the exit code."""
    parser = build_parser()
    arguments = parser.parse_args(argv)
    if arguments.command == "check-allowlist":
        return _run_check_allowlist()
    if arguments.command in (None, "desktop"):
        return _run_desktop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
