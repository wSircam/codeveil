"""Checks: validate the format of the lists in data/.

`check_allowlist` reviews the files in `data/base/<language>/*.txt`,
`data/teams/*.txt` and the library packs `data/libs/*.txt` (format in
codeveil/languages/libraries.py) and returns a list of problems. Each problem is a
string `relative_path:line: message` that NEVER quotes the content of the
line. The function never raises; problems are sorted by path and line.
"""

from __future__ import annotations

import os
import re

from ..languages import libraries

IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PACKAGE_PREFIX_RE = re.compile(r"^[a-z0-9_]+(\.[a-z0-9_]+)*\.$")

# File with its own format: package prefixes ending in a dot.
PACKAGE_PREFIXES_FILE = "package_prefixes.txt"


def _data_dir(data_dir):
    """Resolve the data directory (default: data/ of the package)."""
    if data_dir is not None:
        return data_dir
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def _list_files(data_dir):
    """Deterministic list of relative paths in data/base and data/teams.

    data/base has one folder per language (data/base/kotlin/,
    data/base/swift/); loose .txt files are also checked.
    """
    files = []
    for sub in ("base", "teams"):
        files.extend(_txt_files(data_dir, sub, recurse=(sub == "base")))
    return files


def _txt_files(data_dir, relative, recurse):
    """Relative paths of the .txt files of a folder (and its subfolders)."""
    folder = os.path.join(data_dir, relative)
    if not os.path.isdir(folder):
        return []
    files = []
    for name in sorted(os.listdir(folder)):
        path = relative + "/" + name
        if name.endswith(".txt"):
            files.append(path)
        elif recurse and os.path.isdir(os.path.join(data_dir, path)):
            files.extend(_txt_files(data_dir, path, recurse=False))
    return files


def _read_lines(path, problems, relative):
    """Read a file; if it fails, report a problem and return empty."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read().splitlines()
    except OSError:
        problems.append(relative + ":0: could not read the file")
        return []


def _check_name_line(line, line_number, seen, problems, relative):
    """Validate a content line of a normal list.

    `seen` maps lowercase name -> line number of the first occurrence
    (duplicates are looked up across the whole file, case-insensitive).
    Returns True if the line is a valid name.
    """
    if any(ord(char) > 127 for char in line):
        problems.append(relative + ":" + str(line_number) + ": non-ASCII character")
        return False
    if " " in line or "\t" in line:
        problems.append(relative + ":" + str(line_number) + ": line with spaces")
        return False
    if not IDENT_RE.match(line):
        problems.append(relative + ":" + str(line_number) + ": invalid identifier")
        return False
    key = line.lower()
    if key in seen:
        problems.append(relative + ":" + str(line_number) + ": duplicate of an earlier line")
        return False
    seen[key] = line_number
    return True


def _check_block(block, problems, relative):
    """Check the alphabetical order of a block of (name, line) pairs."""
    for index in range(1, len(block)):
        previous_name = block[index - 1][0]
        current_name = block[index][0]
        if current_name.lower() < previous_name.lower():
            current_line = block[index][1]
            problems.append(relative + ":" + str(current_line) + ": unsorted block")
            return


def _check_prefixes(lines, problems, relative):
    """Validate package_prefixes.txt: line pattern and ASCII, no ordering."""
    for line_number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if any(ord(char) > 127 for char in stripped):
            problems.append(relative + ":" + str(line_number) + ": non-ASCII character")
            continue
        if not PACKAGE_PREFIX_RE.match(stripped):
            problems.append(relative + ":" + str(line_number) + ": invalid package prefix")
    return None


def _check_pack(path, problems, relative):
    """Validate a library pack: its format and the order of its names."""
    lines = _read_lines(path, problems, relative)
    if not lines and problems and problems[-1].startswith(relative + ":"):
        return
    pack_id = os.path.basename(relative)[:-4]
    try:
        libraries.parse_pack(pack_id, "\n".join(lines))
    except libraries.PackFormatError as error:
        problems.append(relative + ":" + str(error))
        return
    block = []
    for line_number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("@"):
            _check_block(block, problems, relative)
            block = []
            continue
        block.append((stripped.split()[0], line_number))
    _check_block(block, problems, relative)


def check_allowlist(data_dir=None):
    """Validate data/base/*.txt, data/teams/*.txt and data/libs/*.txt.

    Returns a list of strings `relative_path:line: message`, without the
    content of the lines. Never raises; problems sorted by path and line.
    """
    root = _data_dir(data_dir)
    problems = []
    for relative in _txt_files(root, "libs", recurse=False):
        _check_pack(os.path.join(root, relative), problems, relative)
    for relative in _list_files(root):
        path = os.path.join(root, relative)
        lines = _read_lines(path, problems, relative)
        if os.path.basename(relative) == PACKAGE_PREFIXES_FILE:
            _check_prefixes(lines, problems, relative)
            continue
        seen = {}
        block = []
        for line_number, line in enumerate(lines, start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                _check_block(block, problems, relative)
                block = []
                continue
            if _check_name_line(stripped, line_number, seen, problems, relative):
                block.append((stripped, line_number))
        _check_block(block, problems, relative)
    problems.sort()
    return problems
