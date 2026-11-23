"""Android XML definition: layouts and resources.

Own lexer in xml_lexer.py; the rules (what is kept and what is
obfuscated) in xml_rules.py, applied by xml_traversal.py over a sink:
Scanner (here) for the pre-scan, the resources of the submission and the
leaks, and Obfuscator (xml_obfuscate.py) to obfuscate. Restoration is in
xml_restore.py.

The XML allowlist reuses the Android lists of Kotlin (data/base/kotlin)
and adds those in data/base/xml (attributes, technical values and style
words). Modules that depend on the rest of the package are imported on
use (avoids cycles with allowlist and restore).
"""

from __future__ import annotations

import re

from . import Language
from .kotlin import KOTLIN
from .xml_lexer import tokenize


class Scanner:
    """Sink that changes nothing and records what would be obfuscated."""

    def __init__(self, allowlist=None):
        self.allowlist = allowlist
        self.first_segments = KOTLIN.first_segments
        self.names = []
        self.resources = []
        self.symbols = {}

    def _note(self, name: str) -> None:
        if name not in self.names:
            self.names.append(name)

    def keeps_package(self, path: str) -> bool:
        return self.allowlist is not None and self.allowlist.keeps_package(path)

    def resource(self, res_type: str, name: str) -> str:
        self._note(name)
        if (res_type, name) not in self.resources:
            self.resources.append((res_type, name))
        return name

    def ident(self, name: str, kind: str) -> str:
        self._note(name)
        self.symbols.setdefault(name, (2, kind))
        return name

    def package(self, name: str) -> str:
        self._note(name)
        self.symbols.setdefault(name, (0, "pkg"))
        return name

    def string(self, body: str) -> str:
        return body

    def comment(self, text: str) -> str:
        return text

    def plugin_value(self, attribute, body):
        return None


def _scan(tokens, allowlist=None) -> Scanner:
    from . import xml_traversal

    scanner = Scanner(allowlist)
    xml_traversal.traverse(tokens, scanner)
    return scanner


def _scan_symbols(tokens) -> dict:
    """Classes (Cls), onClick methods (fn) and packages (pkg) of the XML."""
    return dict(_scan(tokens).symbols)


def _leak_names(tokens, allowlist) -> list:
    """Original XML names to watch in the leak scan."""
    return _scan(tokens, allowlist).names


def _resources(tokens, filename) -> list:
    """(type, name) of the resources of the block, including the file."""
    from .xml_obfuscate import file_type

    found = list(_scan(tokens).resources)
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    res_type = file_type(tokens)
    if res_type is not None and (res_type, stem) not in found:
        found.append((res_type, stem))
    return found


def _obfuscate_block(tokens, ctx) -> str:
    from .xml_obfuscate import obfuscate

    return obfuscate(tokens, ctx, XML)


def _obfuscate_name(filename, tokens, ctx) -> str:
    from .xml_obfuscate import obfuscate_name

    return obfuscate_name(filename, tokens, ctx)


def _restore_block(text, mapping):
    from .xml_restore import restore

    return restore(text, mapping)


XML = Language(
    id="xml",
    extensions=(".xml",),
    fence_tags=("xml",),
    tokenize=tokenize,
    scan_symbols=_scan_symbols,
    data_dir="xml",
    lists=(
        ("android", "../kotlin/android.txt"),
        ("libs", "../kotlin/libs.txt"),
        ("android_xml", "attributes.txt"),
        ("android_xml", "values.txt"),
        ("android_xml", "styles.txt"),
    ),
    package_prefixes="../kotlin/package_prefixes.txt",
    path_statements=(),
    first_segments=KOTLIN.first_segments,
    import_by_allowlist=False,
    import_kinds=frozenset(),
    line_comment="<!--",
    block_comment=("<!--", "-->"),
    # XML has no interpolation: it never matches.
    interpolation=re.compile(r"(?!)"),
    android=True,
    obfuscate_block=_obfuscate_block,
    obfuscate_name=_obfuscate_name,
    restore_block=_restore_block,
    leak_names=_leak_names,
    resources=_resources,
)
