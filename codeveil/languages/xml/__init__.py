"""Android XML definition: layouts and resources.

Own lexer in lexer.py; the rules (what is kept and what is
obfuscated) in rules.py, applied by traversal.py over a sink:
Scanner (here) for the pre-scan, the resources of the submission and the
leaks, and Obfuscator (obfuscate.py) to obfuscate. Restoration is in
restore.py.

Generic XML keeps only XML-standard names (data/base/xml/xml.txt) plus
the common list. The `android` variant adds the Android lists of Kotlin
(data/base/kotlin) and those in data/base/xml (attributes, technical
values and style words), the package prefixes and the Android header
line; it is detected by `xmlns:android`, an `android:` attribute or a
<resources> root. The hooks behave the same for both variants. Modules
that depend on the rest of the package are imported on use (avoids
cycles with allowlist and restore).
"""

from __future__ import annotations

import re

from ...libraries import LibraryPacks
from .. import Language, Variant
from ..kotlin import KOTLIN
from .lexer import tokenize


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
    from . import traversal

    scanner = Scanner(allowlist)
    traversal.traverse(tokens, scanner)
    return scanner


def _scan_symbols(tokens) -> dict:
    """Classes (Cls), onClick methods (fn) and packages (pkg) of the XML."""
    return dict(_scan(tokens).symbols)


def _leak_names(tokens, allowlist) -> list:
    """Original XML names to watch in the leak scan."""
    return _scan(tokens, allowlist).names


# Parts of an obfuscated Android XML that the rules keep on purpose and
# that are not the user's names: the standard namespace prefixes
# (xmlns:app, app:layout_...) and class paths the allowlist keeps
# (<androidx.appcompat.widget.Toolbar>, class="android.widget.Button").
_KEPT_PREFIX_RE = re.compile(r"(?<![\w.:-])(xmlns:)?(android|app|tools)(?=[:=\s])")
_KEPT_TAG_RE = re.compile(r"(<\/?)([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+)(?=[\s/>])")
# A tag with a plain name (<resources>, <string>, <TextView>): Android's own
# elements, which the rules keep; a project view is always written with its
# package (<com.shop.ui.CartView>), so it is never one of these.
_PLAIN_TAG_RE = re.compile(r"(<\/?)([A-Za-z_][\w-]*)(?=[\s/>])")
_KEPT_VALUE_RE = re.compile(r"(=\s*[\"'])([A-Za-z_]\w*(?:[.$][A-Za-z_]\w*)+)(?=[\"'])")


def _mask_kept(code: str, allowlist) -> str:
    """The final XML for the name scan, without the parts the rules keep on
    purpose: a word like `app` of app:layout_constraintTop_toTopOf or
    `widget` of <androidx.appcompat.widget.Toolbar> or `resources` of a
    values file's <resources> belongs to Android, not to the user, even when
    the user also has a name `app` or `resources` (aliased in the code). A custom namespace prefix or a project class path is aliased by
    the rules, so it is never masked and stays scanned."""
    from .rules import KNOWN_NS

    def blank(text: str) -> str:
        return " " * len(text)

    def prefix(match):
        return blank(match.group(0)) if match.group(2) in KNOWN_NS else match.group(0)

    def kept_path(match):
        path = match.group(2)
        if allowlist is not None and allowlist.keeps_package(path.replace("$", ".")):
            return match.group(1) + blank(path)
        return match.group(0)

    code = _KEPT_PREFIX_RE.sub(prefix, code or "")
    code = _PLAIN_TAG_RE.sub(lambda match: match.group(1) + blank(match.group(2)), code)
    code = _KEPT_TAG_RE.sub(kept_path, code)
    return _KEPT_VALUE_RE.sub(kept_path, code)


def _resources(tokens, filename) -> list:
    """(type, name) of the resources of the block, including the file."""
    from .obfuscate import file_type

    found = list(_scan(tokens).resources)
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    res_type = file_type(tokens)
    if res_type is not None and (res_type, stem) not in found:
        found.append((res_type, stem))
    return found


def _obfuscate_block(tokens, ctx) -> str:
    from .obfuscate import obfuscate

    return obfuscate(tokens, ctx, XML)


def _obfuscate_name(filename, tokens, ctx) -> str:
    from .obfuscate import obfuscate_name

    return obfuscate_name(filename, tokens, ctx)


def _restore_block(text, mapping):
    from .restore import restore

    return restore(text, mapping)


def _parses_cleanly(text: str) -> bool:
    """True if the text is well-formed XML once wrapped in a root (a
    fragment may have several roots). Namespaces are not resolved, so an
    undeclared android: prefix is fine. The wrapper makes a DOCTYPE a
    syntax error, so no entity is ever defined or expanded."""
    from xml.parsers import expat

    body = _DECLARATION_RE.sub("", text or "", count=1)
    parser = expat.ParserCreate()
    try:
        parser.Parse("<r>" + body + "</r>", True)
    except expat.ExpatError:
        return False
    return True


_DECLARATION_RE = re.compile(r"^\s*<\?xml[^>]*\?>")

ANDROID = Variant(
    id="android",
    lists=(
        ("android", "../kotlin/android.txt"),
        ("libs", LibraryPacks("jvm")),
        ("android_xml", "attributes.txt"),
        ("android_xml", "values.txt"),
        ("android_xml", "styles.txt"),
    ),
    package_prefixes="../kotlin/package_prefixes.txt",
    prompt_extra_keys=("prompt.extra.androidResources",),
    markers=(
        r"\bxmlns:android\b",
        r"(?<![\w:])android:[A-Za-z_]",
        r"<resources[\s>/]",
    ),
)

XML = Language(
    id="xml",
    extensions=(".xml",),
    fence_tags=("xml",),
    tokenize=tokenize,
    scan_symbols=_scan_symbols,
    data_dir="xml",
    lists=(("xml", "xml.txt"),),
    package_prefixes=None,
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
    mask_kept=_mask_kept,
    resources=_resources,
    parses_cleanly=_parses_cleanly,
    suggests_names=False,
    prompt_new_example="@+id/NEW_tv_notice",
    prompt_file_example="File1.xml",
    variants=(ANDROID,),
)

LANGUAGE = XML
