"""Library packs: the public names of one third-party library.

A pack is a file data/libs/<id>.txt. Header lines start with "@"; every
other non-blank, non-comment line is a public name of the library that is
left unobfuscated:

    # Retrofit: HTTP client.
    @name Retrofit
    @ecosystem jvm
    @packages retrofit2.
    Body
    Call
    awaitResponse @since 2.6

- @name: display name (required).
- @ecosystem: the languages that can use the library (required). A
  language takes the packs of an ecosystem through a PACKS entry in its
  lists (for example ("libs", LibraryPacks("jvm"))).
- @packages: package prefixes of the library (end in a dot,
  space-separated). An import under one of them turns the pack on for the
  chat (detect), and while the pack is on those imports are left as they
  are. A pack without @packages or @modules is never detected.
- @modules: module names for languages without packages (Swift:
  `import SwiftData`). An import whose first segment is one of them
  turns the pack on. The module name itself must also be listed as a
  name so that the import is left as it is.
- @languages: ids of the languages (codeveil/languages) the library is
  used from (for example `@languages kotlin` for a Kotlin-only library,
  `@languages java kotlin xml` for one with widgets in Android layouts).
  Optional; without it a jvm library goes with Java and Kotlin, and a
  library of another ecosystem with every language of that ecosystem
  (chat/packs.py DEFAULT_LANGUAGES). It only decides which libraries the
  Libraries panel offers for the files of a chat; detection by import
  and the names kept do not depend on it.
- @verified: versions of the library whose public API was checked
  against the names of the pack (space-separated, for example
  `@verified 2.9.0 2.11.0`). Optional and informative only: it is shown
  in the library list of the docs (tools/library_docs.py) and never
  changes which names are kept. A version is listed only after it was
  really checked; no range is implied between two listed versions.
- Names are case-sensitive: a type and a member that differ only in case
  (Body and body) are two names. Types and members usually go in two
  blocks separated by a comment line; each block is sorted.
- A name may carry "@since X" and/or "@until Y" (versions, inclusive
  since, exclusive until). One file covers every version of a library:
  without a known version, every name of the file counts.

The pack id is the file name without ".txt" (lowercase letters, digits and
dashes). A major version that changes the package is a different library
with its own id (rxjava2, rxjava3).
"""

from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass, field

PACK_ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PACKAGE_RE = re.compile(r"^[a-z0-9_]+(\.[a-z0-9_]+)*\.$")
VERSION_RE = re.compile(r"^[0-9]+(\.[0-9]+)*$")
HEADERS = ("name", "ecosystem", "packages", "modules", "languages", "verified")
NAME_TAGS = ("since", "until")

_LOCK = threading.Lock()
_CACHE = {}


@dataclass(frozen=True)
class LibraryPacks:
    """Lists entry of a Language: the names of every pack of an ecosystem."""

    ecosystem: str


@dataclass(frozen=True)
class Pack:
    """One library pack."""

    id: str
    name: str
    ecosystem: str
    packages: tuple = ()
    modules: tuple = ()
    # Language ids the library is used from (@languages); () = every
    # language of its ecosystem.
    languages: tuple = ()
    # Versions checked against the names (@verified), as written.
    verified: tuple = ()
    # {name: (since, until)}; each is a version string or "".
    names: dict = field(default_factory=dict)


class PackFormatError(ValueError):
    """A pack file does not follow the format (message: line and reason,
    never the content of the line)."""


def builtin_dir() -> str:
    """data/libs of the package."""
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "libs")


def parse_pack(pack_id: str, text: str) -> Pack:
    """Parses one pack file; PackFormatError on the first problem."""
    if not PACK_ID_RE.match(pack_id):
        raise PackFormatError("0: invalid pack id")
    headers = {}
    names = {}
    seen = set()
    for number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if any(ord(char) > 127 for char in stripped):
            raise PackFormatError("%d: non-ASCII character" % number)
        parts = stripped.split()
        if parts[0].startswith("@"):
            key = parts[0][1:]
            if key not in HEADERS:
                raise PackFormatError("%d: unknown header" % number)
            if names:
                raise PackFormatError("%d: header after the names" % number)
            if key in headers:
                raise PackFormatError("%d: repeated header" % number)
            values = parts[1:]
            if not values:
                raise PackFormatError("%d: empty header" % number)
            if key == "packages" and not all(PACKAGE_RE.match(value) for value in values):
                raise PackFormatError("%d: invalid package prefix" % number)
            if key == "modules" and not all(NAME_RE.match(value) for value in values):
                raise PackFormatError("%d: invalid module name" % number)
            if key == "ecosystem" and (len(values) != 1 or not PACK_ID_RE.match(values[0])):
                raise PackFormatError("%d: invalid ecosystem" % number)
            if key == "languages" and not all(PACK_ID_RE.match(value) for value in values):
                raise PackFormatError("%d: invalid language id" % number)
            if key == "verified" and not all(VERSION_RE.match(value) for value in values):
                raise PackFormatError("%d: invalid verified version" % number)
            headers[key] = values
            continue
        name = parts[0]
        if not NAME_RE.match(name):
            raise PackFormatError("%d: invalid identifier" % number)
        # Exact duplicates only: a library may have both a type and a
        # member that differ in case (the Body annotation, body()).
        if name in seen:
            raise PackFormatError("%d: duplicate name" % number)
        seen.add(name)
        tags = {"since": "", "until": ""}
        rest = parts[1:]
        if len(rest) % 2:
            raise PackFormatError("%d: invalid version tag" % number)
        for index in range(0, len(rest), 2):
            tag, version = rest[index], rest[index + 1]
            if not tag.startswith("@") or tag[1:] not in NAME_TAGS or tags[tag[1:]]:
                raise PackFormatError("%d: invalid version tag" % number)
            if not VERSION_RE.match(version):
                raise PackFormatError("%d: invalid version" % number)
            tags[tag[1:]] = version
        names[name] = (tags["since"], tags["until"])
    for required in ("name", "ecosystem"):
        if required not in headers:
            raise PackFormatError("0: missing @%s header" % required)
    if not names:
        raise PackFormatError("0: the pack has no names")
    return Pack(
        id=pack_id,
        name=" ".join(headers["name"]),
        ecosystem=headers["ecosystem"][0],
        packages=tuple(headers.get("packages", ())),
        modules=tuple(headers.get("modules", ())),
        languages=tuple(headers.get("languages", ())),
        verified=tuple(headers.get("verified", ())),
        names=names,
    )


def load_packs(folder: str) -> tuple:
    """Every valid pack of a folder, sorted by id. Invalid files are
    skipped (check_allowlist reports them)."""
    packs = []
    try:
        entries = sorted(os.listdir(folder))
    except OSError:
        return ()
    for filename in entries:
        if not filename.endswith(".txt"):
            continue
        try:
            with open(os.path.join(folder, filename), "r", encoding="utf-8") as handle:
                text = handle.read()
            packs.append(parse_pack(filename[:-4], text))
        except (OSError, UnicodeDecodeError, PackFormatError):
            continue
    return tuple(packs)


def builtin_packs() -> tuple:
    """The packs shipped in data/libs (cached)."""
    folder = builtin_dir()
    with _LOCK:
        if folder not in _CACHE:
            _CACHE[folder] = load_packs(folder)
        return _CACHE[folder]


def packs_of(ecosystem: str, packs=None) -> tuple:
    """The packs of an ecosystem."""
    packs = builtin_packs() if packs is None else packs
    return tuple(pack for pack in packs if pack.ecosystem == ecosystem)


def names_of(packs) -> dict:
    """{name: pack id} of the union of the packs (first pack wins)."""
    names = {}
    for pack in packs:
        for name in pack.names:
            names.setdefault(name, pack.id)
    return names


def prefixes_of(packs) -> tuple:
    """Package prefixes of the packs, without repeats, in order."""
    prefixes = []
    for pack in packs:
        for prefix in pack.packages:
            if prefix not in prefixes:
                prefixes.append(prefix)
    return tuple(prefixes)


def detect(routes, packs=None) -> set:
    """Ids of the packs that one of the import routes belongs to.

    A route is the dotted path of an import ("retrofit2.http.GET"); it
    belongs to a pack when it starts with one of the pack's @packages or
    its first segment is one of the pack's @modules.
    Only imports turn a pack on: a library that is not imported stays off
    and its names are obfuscated (the safe failure).
    """
    packs = builtin_packs() if packs is None else packs
    found = set()
    for route in routes:
        candidate = route + "."
        module = route.split(".", 1)[0]
        for pack in packs:
            if module in pack.modules or any(
                candidate.startswith(prefix) for prefix in pack.packages
            ):
                found.add(pack.id)
    return found


def select(packs, active) -> tuple:
    """The packs whose id is in `active`; every pack when active is None."""
    if active is None:
        return tuple(packs)
    return tuple(pack for pack in packs if pack.id in active)
