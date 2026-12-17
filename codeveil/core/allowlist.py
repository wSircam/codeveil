"""Allowlist: decides which names are left unobfuscated.

What is in the allowlist stays as is; everything else is obfuscated.
Decision order of keeps(name): a sensitive term beats everything, then
force_obfuscate, then NEW_ names, then the lists (including the generic
names list, common), then short names.

The base lists are per unit (see codeveil/languages): a language's own
lists (data/base/<language>/, its generic variant) plus, for a variant,
the variant's lists. An Allowlist has active units (keys from
languages.unit_key: "kotlin", "xml/android"): only their base lists
count. Without active units only the language-independent lists count
(common, team, user, extras): there is no default language. obfuscate
builds the union allowlist of the submission (prose, reservation, leak
scan) and a per-block one with for_unit (each block keeps only the names
of its own unit plus the language-independent ones).
"""

from __future__ import annotations

import copy
import os
import re

from .. import languages
from ..languages import libraries

NEW_NAME_RE = re.compile(r"^NEW_[A-Za-z0-9_]+$")

# Lists common to all languages, in lookup order.
_COMMON_CATEGORIES = ("common", "team", "user")


def _read_names(path: str) -> list:
    """Read one name per line; ignore blanks and comments. Never raises."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return []
    names = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        names.append(stripped)
    return names


class Allowlist:
    """Lists of names left unobfuscated, with their category."""

    def __init__(
        self,
        lists: dict = None,
        package_prefixes: dict = None,
        terms: tuple = (),
        force_obfuscate: frozenset = frozenset(),
        extra_keep: frozenset = frozenset(),
        keep_short_names: bool = True,
        max_short_len: int = 2,
        base: dict = None,
        active_units: tuple = (),
    ) -> None:
        """Internal constructor; use load_default to load from data/.

        lists: lists common to all languages {category: {name: category}}
        (team, user). base: {unit key: ((category, {name: category}), ...)}
        in lookup order; a language id holds the language's own lists and
        language/variant only the variant's additions. package_prefixes:
        {unit key: (prefixes)}.
        """
        self._lists = lists if lists is not None else {}
        self._base = base if base is not None else {}
        self._package_prefixes = package_prefixes if package_prefixes is not None else {}
        self._units = tuple(active_units)
        self._keys = self._lookup_keys()
        # Terms as given (for the map) and lowercase for the
        # case-insensitive comparison in keeps.
        self._terms_original = tuple(terms)
        self._terms = tuple(term.lower() for term in terms)
        self._force_obfuscate = frozenset(force_obfuscate)
        self._extra_keep = frozenset(extra_keep)
        self._keep_short_names = keep_short_names
        self._max_short_len = max_short_len
        # Names added by the view access plugins.
        self._plugin = {}

    @classmethod
    def load_default(
        cls,
        teams=(),
        extra_keep=(),
        force_obfuscate=(),
        terms=(),
        home=None,
        keep_short_names: bool = True,
        max_short_len: int = 2,
        active_units=(),
        active_packs=None,
    ) -> "Allowlist":
        """Load data/base/<language> (and its variants), data/teams and
        home/user.txt.

        active_packs: ids of the library packs (data/libs) whose names and
        package prefixes count; None counts every pack (lists checks and
        standalone obfuscation). A chat passes the packs it detected.
        """
        data_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
        base = {}
        prefixes = {}

        def read_list(folder, category, source):
            # A LibraryPacks entry stands for the names of every library
            # pack of its ecosystem (data/libs, see codeveil/languages/libraries.py).
            if isinstance(source, libraries.LibraryPacks):
                packs = libraries.select(libraries.packs_of(source.ecosystem), active_packs)
                return (category, {name: category for name in libraries.names_of(packs)})
            names = _read_names(os.path.join(folder, source))
            return (category, {name: category for name in names})

        def read_lists(folder, pairs):
            return tuple(read_list(folder, category, source) for category, source in pairs)

        def read_prefixes(folder, filename, pairs):
            found = list(_read_names(os.path.join(folder, filename))) if filename else []
            for _category, source in pairs:
                if isinstance(source, libraries.LibraryPacks):
                    packs = libraries.select(libraries.packs_of(source.ecosystem), active_packs)
                    for prefix in libraries.prefixes_of(packs):
                        if prefix not in found:
                            found.append(prefix)
            return tuple(found)

        for language in languages.all_languages():
            folder = os.path.join(data_dir, "base", language.data_dir)
            base[language.id] = read_lists(folder, language.lists)
            if language.package_prefixes:
                prefixes[language.id] = read_prefixes(
                    folder, language.package_prefixes, language.lists)
            for variant in language.variants:
                key = languages.unit_key(language.id, variant.id)
                base[key] = read_lists(folder, variant.lists)
                if variant.package_prefixes:
                    prefixes[key] = read_prefixes(folder, variant.package_prefixes, variant.lists)
        lists = {}
        # Generic low-value names (data/base/common.txt): all languages.
        lists["common"] = {
            name: "common"
            for name in _read_names(os.path.join(data_dir, "base", "common.txt"))
        }
        team_names = {}
        for team in teams:
            path = os.path.join(data_dir, "teams", str(team) + ".txt")
            for name in _read_names(path):
                team_names.setdefault(name, "team")
        lists["team"] = team_names
        user_names = {}
        if home:
            # The user list file name is part of the on-disk settings
            # protocol written by settings.py.
            user_path = os.path.join(str(home), "user.txt")
            for name in _read_names(user_path):
                user_names.setdefault(name, "user")
        lists["user"] = user_names
        return cls(
            lists=lists,
            package_prefixes=prefixes,
            terms=terms,
            force_obfuscate=frozenset(force_obfuscate),
            extra_keep=frozenset(extra_keep),
            keep_short_names=keep_short_names,
            max_short_len=max_short_len,
            base=base,
            active_units=active_units,
        )

    @property
    def units(self) -> tuple:
        """Active unit keys (may be empty: no language lists)."""
        return self._units

    def with_units(self, keys) -> "Allowlist":
        """Copy that shares the lists, plugin and extras, with other
        active units."""
        clone = copy.copy(self)
        clone._units = tuple(keys)
        clone._keys = clone._lookup_keys()
        return clone

    def for_unit(self, language_id: str, variant_id: str = "") -> "Allowlist":
        """Per-block copy: only the lists of one unit (plus the
        language-independent ones)."""
        return self.with_units((languages.unit_key(language_id, variant_id),))

    def _lookup_keys(self) -> tuple:
        """Base keys to look at, in order: for each active unit its
        language and then its variant, without repeats."""
        keys = []
        for unit in self._units:
            language_id, _ = languages.parse_unit(unit)
            for key in (language_id, unit):
                if key not in keys:
                    keys.append(key)
        return tuple(keys)

    def _unit_category(self, keys, name: str) -> str | None:
        """Category of the first base list of keys that holds the name."""
        for key in keys:
            for category, names in self._base.get(key, ()):
                if name in names:
                    return category
        return None

    def _shared_category(self, name: str) -> str | None:
        """Category of a language-independent list that holds the name."""
        for category in _COMMON_CATEGORIES:
            if name in self._lists.get(category, {}):
                return category
        if name in self._plugin:
            return self._plugin[name]
        if name in self._extra_keep:
            return "extra"
        return None

    def with_extra(self, category: str, names) -> "Allowlist":
        """Copy that also keeps the given names (with that category)."""
        clone = copy.copy(self)
        clone._plugin = dict(self._plugin)
        for name in names:
            clone._plugin.setdefault(name, category)
        return clone

    def _in_lists(self, name: str) -> str | None:
        """Category of the first list that contains the name, or None."""
        category = self._unit_category(self._keys, name)
        if category is not None:
            return category
        return self._shared_category(name)

    @property
    def terms(self) -> tuple:
        """Sensitive terms as given (with their original case)."""
        return self._terms_original

    def keeps(self, name: str) -> bool:
        """True if the name is left unobfuscated (see the decision order)."""
        if not name:
            return False
        lowered = name.lower()
        for term in self._terms:
            if term and term in lowered:
                return False
        if name in self._force_obfuscate:
            return False
        if NEW_NAME_RE.match(name):
            return True
        if self._in_lists(name) is not None:
            return True
        if self._keep_short_names and len(name) <= self._max_short_len:
            return True
        return False

    def keeps_everywhere(self, name: str) -> bool:
        """True if every active unit keeps the name: kept by a
        language-independent rule (common, team, user, extras, NEW_, short
        names) or by the base lists of each active unit."""
        if not self.keeps(name):
            return False
        if len(self._units) <= 1 or NEW_NAME_RE.match(name):
            return True
        if self._shared_category(name) is not None:
            return True
        if self._keep_short_names and len(name) <= self._max_short_len:
            return True
        for unit in self._units:
            language_id, _ = languages.parse_unit(unit)
            keys = (language_id, unit) if unit != language_id else (unit,)
            if self._unit_category(keys, name) is None:
                return False
        return True

    def keeps_package(self, dotted: str) -> bool:
        """True if the package path starts with an allowed prefix."""
        candidate = dotted + "."
        for key in self._keys:
            for prefix in self._package_prefixes.get(key, ()):
                if candidate.startswith(prefix):
                    return True
        return False

    def category_of(self, name: str) -> str | None:
        """Category of the name for the report, or None if it is obfuscated."""
        if NEW_NAME_RE.match(name):
            return "new"
        category = self._in_lists(name)
        if category is not None:
            return category
        if self._keep_short_names and len(name) <= self._max_short_len:
            return "short"
        return None
