"""Part of the chat map for Android resources.

Stores (type, key) -> alias res_<type>_<n> with one counter per type.
The key is the R form of the name (dots -> underscore); if a style was
seen with dots in the XML, that form is remembered to restore the XML.
ensure is idempotent and skips reserved aliases.

In the map JSON it only appears if it has something: a map without
resources (Kotlin or Swift without Android) serializes as it did before
Android support.
"""

from __future__ import annotations

from . import resources


class ResourceMap:
    """Resource aliases per type, deterministic and serializable."""

    def __init__(self):
        self.by_type = {}  # type -> {key: alias}
        self.counters = {}  # type -> last number used
        self.forms = {}  # alias -> dotted form (styles only)
        self._by_alias = {}  # alias -> (type, key)

    def is_empty(self) -> bool:
        return not self.by_type

    def _next(self, res_type: str, reserved) -> str:
        while True:
            self.counters[res_type] = self.counters.get(res_type, 0) + 1
            alias = resources.alias(res_type, self.counters[res_type])
            if alias not in reserved:
                return alias

    def ensure(self, res_type: str, name: str, reserved=()) -> str:
        """Stable alias of the resource; NEW_ names are not obfuscated."""
        if resources.is_new(name):
            return name
        key = resources.key(name)
        table = self.by_type.setdefault(res_type, {})
        alias = table.get(key)
        if alias is None:
            alias = self._next(res_type, reserved)
            table[key] = alias
            self._by_alias[alias] = (res_type, key)
        if name != key:
            self.forms.setdefault(alias, name)
        return alias

    def alias_of(self, res_type: str, name: str):
        """Alias of an already registered resource, or None."""
        return self.by_type.get(res_type, {}).get(resources.key(name))

    def names(self, res_type: str) -> list:
        """Registered keys of a type (registration order)."""
        return list(self.by_type.get(res_type, {}))

    def find(self, name: str):
        """Alias of a name without a type (prose): the first type in PRIORITY."""
        key = resources.key(name)
        for res_type in resources.PRIORITY:
            alias = self.by_type.get(res_type, {}).get(key)
            if alias is not None:
                return alias
        return None

    def original(self, alias: str, xml: bool = False):
        """Original name of an alias (R form or XML form), or None."""
        entry = self._by_alias.get(alias)
        if entry is None:
            return None
        if xml:
            return self.forms.get(alias, entry[1])
        return entry[1]

    def table(self, xml: bool = False) -> dict:
        """alias -> original name, to restore."""
        return {
            alias: (self.forms.get(alias, key) if xml else key)
            for alias, (_, key) in sorted(self._by_alias.items())
        }

    def to_dict(self) -> dict:
        return {
            "resources": {res_type: dict(table) for res_type, table in self.by_type.items()},
            "res_counters": dict(self.counters),
            "res_forms": dict(self.forms),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ResourceMap":
        resource_map = cls()
        for res_type, table in (data.get("resources") or {}).items():
            if res_type not in resources.TYPES or not isinstance(table, dict):
                continue
            resource_map.by_type[res_type] = dict(table)
            for key, alias in table.items():
                resource_map._by_alias[alias] = (res_type, key)
        for res_type, value in (data.get("res_counters") or {}).items():
            if res_type in resources.TYPES:
                resource_map.counters[res_type] = int(value)
        resource_map.forms = dict(data.get("res_forms") or {})
        return resource_map
