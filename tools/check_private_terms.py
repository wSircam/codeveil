"""Developer tool: fails if any private term appears in the files about to be committed.

The terms (employer names, provider hosts, package prefixes, model ids...) live
OUTSIDE the repository, one per line, in the file named by the environment
variable CODEVEIL_PRIVATE_TERMS (default: ~/.codeveil-dev/private-terms.txt).
Lines starting with # and blank lines are ignored. Matching is case-insensitive.

    python tools/check_private_terms.py            # staged files (git diff --cached)
    python tools/check_private_terms.py --all      # every tracked file
    python tools/check_private_terms.py --history  # every commit of every branch

Use it as a pre-commit hook:  echo 'python tools/check_private_terms.py' > .git/hooks/pre-commit
Never commit the terms file. This is not part of the shipped package.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

DEFAULT_TERMS = Path.home() / ".codeveil-dev" / "private-terms.txt"


def load_terms() -> list[str]:
    path = Path(os.environ.get("CODEVEIL_PRIVATE_TERMS", DEFAULT_TERMS))
    if not path.is_file():
        print(f"check_private_terms: no terms file at {path}; nothing checked.", file=sys.stderr)
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [line.strip().lower() for line in lines if line.strip() and not line.startswith("#")]


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stdout


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--all", action="store_true", help="check every tracked file")
    group.add_argument("--history", action="store_true", help="check every commit")
    args = parser.parse_args()

    terms = load_terms()
    if not terms:
        return 0

    hits = 0
    if args.history:
        messages = git("log", "--all", "--format=%B").lower()
        for number, term in enumerate(terms, 1):
            if git("log", "--all", "-i", "-S", term, "--format=%h").strip() or term in messages:
                print(f"private term #{number} found in the history")
                hits += 1
    else:
        if args.all:
            files = git("ls-files").splitlines()
            read = lambda name: Path(name).read_bytes()  # noqa: E731
        else:
            files = git("diff", "--cached", "--name-only", "--diff-filter=ACMR").splitlines()
            read = lambda name: subprocess.run(  # noqa: E731
                ["git", "show", f":{name}"], check=True, capture_output=True).stdout
        for name in files:
            try:
                text = read(name).decode("utf-8", errors="ignore").lower()
            except (OSError, subprocess.CalledProcessError):
                continue
            for number, term in enumerate(terms, 1):
                if term in text:
                    # Print the term's number, never the term, so the output is safe to share.
                    print(f"{name}: private term #{number}")
                    hits += 1
    if hits:
        print("check_private_terms: remove the private data above before committing.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
