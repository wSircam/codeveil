"""Startup CLI: --version, --help, local server and check-allowlist.

Without a subcommand (or with the server subcommand) it starts the local
page. The rest of the subcommands (obfuscate, deobfuscate, demo) arrive
in later stages.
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
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Server port (default 8765 or config.json).",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="Do not open the browser on start (for servers and CI); "
        "the launch URL is still printed.",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help=argparse.SUPPRESS,  # no-op: opening is the default now
    )
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser(
        "server",
        help="Starts the local page (also the default mode).",
    )
    subparsers.add_parser(
        "desktop",
        help="Starts the desktop app (needs: pip install \"codeveil[desktop]\").",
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
    if arguments.command == "desktop":
        return _run_desktop()
    if arguments.command in (None, "server"):
        from .web.server import launch_server

        return launch_server(port=arguments.port, open_browser=not arguments.no_open)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
