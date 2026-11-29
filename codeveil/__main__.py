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


def main(argv=None) -> int:
    """CLI entry point. Returns the exit code."""
    parser = build_parser()
    arguments = parser.parse_args(argv)
    if arguments.command == "check-allowlist":
        return _run_check_allowlist()
    if arguments.command in (None, "server"):
        from .web.server import launch_server

        return launch_server(port=arguments.port, open_browser=not arguments.no_open)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
