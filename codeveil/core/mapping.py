"""Per-chat alias map.

A Mapping stores the correspondence original name -> alias for symbols,
strings, terms and files. Counters are per prefix and start at 1.
`ensure_*` is idempotent: asking twice for the same thing returns the
same alias. `reserve(names)` marks names that no alias may use; if a
candidate alias is reserved, it jumps to the next number. Reserved names
with the shape of an alias (a real fn1, or URL_1 typed in a message) are
saved with the map: every later send re-sends the earlier turns, so an
alias created later must not take one of them either. TERM_n is restored
in any case, so a reserved term_1 also keeps TERM_1 from being used.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from ..android import resources as _resources
from ..android.resource_map import ResourceMap
from ..configuration import migrations

MAP_VERSION = migrations.MAP.current

# Alias prefixes and their counters.
PREFIXES = ("Cls", "fn", "prop", "CONST", "pkg", "STR", "TERM", "File",
            "URL", "EMAIL", "IP", "HOST")
# Prefixes written with an underscore before the number (CONST_1, URL_1).
_UNDERSCORE = ("CONST", "STR", "TERM", "URL", "EMAIL", "IP", "HOST")
# Network marker prefix of each kind of value found in prose.
NETWORK_PREFIXES = {"url": "URL", "email": "EMAIL", "ip": "IP", "host": "HOST"}

# Prefixes from longest to shortest (sorted once).
_PREFIXES_BY_LENGTH = tuple(sorted(PREFIXES, key=len, reverse=True))

# scan_symbols kinds -> alias prefix.
KIND_TO_PREFIX = {
    "Cls": "Cls",
    "fn": "fn",
    "prop": "prop",
    "CONST": "CONST",
    "pkg": "pkg",
}

_BACKTICKS = "`"
# TERM_n in any case: restore turns term_1 into the term too.
TERM_SHAPE_RE = re.compile(r"[Tt][Ee][Rr][Mm]_\d+")


def _strip_backticks(name: str) -> str:
    """Remove the backticks at both ends if present."""
    if len(name) >= 2 and name.startswith(_BACKTICKS) and name.endswith(_BACKTICKS):
        return name[1:-1]
    return name


def _alias_format(prefix: str, number: int) -> str:
    """CONST, STR, TERM and the network markers use an underscore; the
    others are glued."""
    if prefix in _UNDERSCORE:
        return "%s_%d" % (prefix, number)
    return "%s%d" % (prefix, number)


def _alias_parse(alias: str):
    """Return (prefix, number) or None if it does not have the shape of an alias.

    Order matters: longest prefixes first so that "CONST_1" is not
    confused with something else and "Cls10" is not split as "Cls1" + "0".
    """
    for prefix in _PREFIXES_BY_LENGTH:
        if prefix in _UNDERSCORE:
            marker = prefix + "_"
            if not alias.startswith(marker):
                continue
            rest = alias[len(marker) :]
        elif alias.startswith(prefix):
            rest = alias[len(prefix) :]
        else:
            continue
        if rest.isdigit():
            return prefix, int(rest)
    # Android resource alias: res_<type>_<n>.
    resource = _resources.parse(alias)
    if resource is not None:
        return "res_" + resource[0], resource[1]
    return None


class Mapping:
    """Name -> alias map per chat. Deterministic and serializable."""

    def __init__(self):
        self.counters = {prefix: 0 for prefix in PREFIXES}
        self.symbols = {}  # name -> {"alias": ..., "kind": ...}
        self.strings = {}  # alias -> original literal with delimiters
        self.terms = {}  # term -> alias
        # Network values typed in prose (URLs, emails, IPs, hosts) -> marker
        # (URL_1, EMAIL_1, IP_1, HOST_1). The AI never sees the value.
        self.network = {}
        self.files = {}  # original name -> obfuscated name
        self.reserved = set()
        self.created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
        self._strings_by_literal = {}  # literal -> alias (internal index)
        self.resources = ResourceMap()  # Android resources

    # ------------------------------------------------------------------
    # Reservation
    # ------------------------------------------------------------------

    def reserve(self, names) -> None:
        """Names that no alias may use. Idempotent."""
        for name in names:
            if name:
                self.reserved.add(name)

    def _taken(self, alias: str) -> bool:
        if alias in self.reserved:
            return True
        if alias.startswith("TERM_"):
            lowered = alias.lower()
            return any(name.lower() == lowered for name in self.reserved)
        return False

    def _next_alias(self, prefix: str) -> str:
        """Next free alias of the prefix, skipping reserved ones."""
        while True:
            self.counters[prefix] += 1
            alias = _alias_format(prefix, self.counters[prefix])
            if not self._taken(alias):
                return alias

    def known_aliases(self) -> set:
        """Every alias this map hands out: symbols, strings, terms, network
        markers, alias file stems and Android resources."""
        aliases = {entry["alias"] for entry in self.symbols.values()}
        aliases.update(self.strings)
        aliases.update(self.terms.values())
        aliases.update(self.network.values())
        for obfuscated in self.files.values():
            aliases.add(obfuscated.split(".", 1)[0].split(" ", 1)[0])
        for by_key in self.resources.by_type.values():
            aliases.update(by_key.values())
        return aliases

    # ------------------------------------------------------------------
    # ensure_* (idempotent)
    # ------------------------------------------------------------------

    def ensure_symbol(self, name: str, kind: str) -> str:
        """Stable alias for an original name; the kind is kept."""
        name = _strip_backticks(name)
        entry = self.symbols.get(name)
        if entry is not None:
            return entry["alias"]
        prefix = KIND_TO_PREFIX.get(kind, "prop")
        alias = self._next_alias(prefix)
        self.symbols[name] = {"alias": alias, "kind": kind}
        return alias

    def assign_new_name(self, real: str, new: str, kind: str) -> None:
        """Register the real name the human chose for an AI NEW_: real ->
        new alias (the same NEW_x). From here on, code with `real` comes
        out as NEW_x and NEW_x is restored to `real`. The validations
        live in bautizo.py."""
        self.symbols[real] = {"alias": new, "kind": kind}

    def assigned_new_names(self) -> dict:
        """NEW_x -> real name of the NEW_ names that were named (stable order)."""
        names = {}
        for name in sorted(self.symbols):
            alias = self.symbols[name]["alias"]
            if alias.startswith("NEW_"):
                names[alias] = name
        return names

    def ensure_string(self, literal: str) -> str:
        """STR_n alias for a whole literal (with delimiters)."""
        alias = self._strings_by_literal.get(literal)
        if alias is not None:
            return alias
        alias = self._next_alias("STR")
        self._strings_by_literal[literal] = alias
        self.strings[alias] = literal
        return alias

    def ensure_term(self, term: str) -> str:
        """TERM_n alias for a sensitive term."""
        alias = self.terms.get(term)
        if alias is not None:
            return alias
        alias = self._next_alias("TERM")
        self.terms[term] = alias
        return alias

    def ensure_network(self, kind: str, value: str) -> str:
        """URL_n / EMAIL_n / IP_n / HOST_n marker of a network value."""
        alias = self.network.get(value)
        if alias is not None:
            return alias
        alias = self._next_alias(NETWORK_PREFIXES[kind])
        self.network[value] = alias
        return alias

    def ensure_file(self, original: str, obfuscated: str) -> str:
        """Register original file name -> obfuscated. Idempotent."""
        existing = self.files.get(original)
        if existing is not None:
            return existing
        self.files[original] = obfuscated
        return obfuscated

    def next_file_alias(self) -> str:
        """File_n alias for a file without a symbol."""
        return self._next_alias("File")

    def ensure_resource(self, res_type: str, name: str) -> str:
        """res_<type>_<n> alias of an Android resource."""
        return self.resources.ensure(res_type, name, self.reserved)

    def resource_alias(self, res_type: str, name: str):
        """Alias of an already registered resource; None if it does not exist."""
        return self.resources.alias_of(res_type, name)

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def original_of(self, alias: str):
        """Original name of a symbol alias; None if it does not exist."""
        for name, entry in self.symbols.items():
            if entry["alias"] == alias:
                return name
        return None

    def alias_of(self, name: str):
        """Alias of an already registered symbol; None if it does not exist.

        If the map has Android resources, it also looks for a resource
        with that name and for the forms derived by the view access
        plugins (tvName of tv_name); that way the prompt uses the same alias.
        """
        entry = self.symbols.get(_strip_backticks(name))
        if entry is not None:
            return entry["alias"]
        if self.resources.is_empty():
            return None
        alias = self.resources.find(name)
        if alias is not None:
            return alias
        from ..android import view_access

        return view_access.prose_alias(self, name)

    def term_of(self, alias: str):
        """Original term of a TERM_n alias; None if it does not exist."""
        for term, term_alias in self.terms.items():
            if term_alias == alias:
                return term
        return None

    def string_of(self, alias: str):
        """Original literal of a STR_n alias; None if it does not exist."""
        return self.strings.get(alias)

    def is_alias(self, text: str) -> bool:
        """True if text has the shape of an alias (Cls1, fn2, CONST_1, ...)."""
        return _alias_parse(text) is not None

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------

    def to_json(self) -> str:
        """Serialize the map; counters continue on reload."""
        data = {
            "version": MAP_VERSION,
            "created": self.created,
            "counters": dict(self.counters),
            "symbols": self.symbols,
            "strings": self.strings,
            "terms": self.terms,
            "files": self.files,
        }
        if self.network:
            data["network"] = self.network
        saved = sorted(name for name in self.reserved
                       if self.is_alias(name) or TERM_SHAPE_RE.fullmatch(name))
        if saved:
            data["reserved"] = saved
        if not self.resources.is_empty():
            data.update(self.resources.to_dict())
        return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> "Mapping":
        """Load the map; counters continue on reload."""
        data = json.loads(text)
        mapping = cls()
        mapping.created = data.get("created", mapping.created)
        for prefix, value in data.get("counters", {}).items():
            if prefix in mapping.counters:
                mapping.counters[prefix] = int(value)
        mapping.symbols = dict(data.get("symbols", {}))
        mapping.strings = dict(data.get("strings", {}))
        # Inverse internal index so that ensure_string is idempotent.
        for alias, literal in mapping.strings.items():
            mapping._strings_by_literal[literal] = alias
        mapping.terms = dict(data.get("terms", {}))
        mapping.files = dict(data.get("files", {}))
        mapping.network = {str(value): str(alias)
                           for value, alias in dict(data.get("network", {})).items()}
        mapping.resources = ResourceMap.from_dict(data)
        mapping.reserved = {str(name) for name in data.get("reserved", []) if name}
        return mapping
