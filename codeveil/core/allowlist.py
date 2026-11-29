"""Allowlist: decides which names are left unobfuscated.

What is in the allowlist stays as is; everything else is obfuscated.
Decision order of keeps(name): a sensitive term beats everything, then
force_obfuscate, then NEW_ names, then the lists (including the generic
names list, common), then short names.

The base lists are per language (data/base/<language>/, see
codeveil/languages). An Allowlist has active languages: only their base
lists count. Without explicit languages the active one is Kotlin;
obfuscate activates the languages of the blocks of the submission (all
together, so that a name gets a single decision across the submission).
"""

from __future__ import annotations

import copy
import os
import re

from .. import languages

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
        active_languages: tuple = (),
    ) -> None:
        """Internal constructor; use load_default to load from data/.

        lists: lists common to all languages {category: {name: category}}
        (team, user). base: {language: ((category, {name: category}), ...)}
        in lookup order. package_prefixes: {language: (prefixes)}.
        """
        self._lists = lists if lists is not None else {}
        self._base = base if base is not None else {}
        self._package_prefixes = package_prefixes if package_prefixes is not None else {}
        self._explicit = tuple(active_languages)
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
        active_languages=(),
    ) -> "Allowlist":
        """Load data/base/<language>, data/teams and home/user.txt."""
        data_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
        base = {}
        prefixes = {}
        for language in languages.all_languages():
            folder = os.path.join(data_dir, "base", language.data_dir)
            base[language.id] = tuple(
                (category, {name: category for name in _read_names(os.path.join(folder, filename))})
                for category, filename in language.lists
            )
            if language.package_prefixes:
                prefixes[language.id] = tuple(
                    _read_names(os.path.join(folder, language.package_prefixes))
                )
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
            active_languages=active_languages,
        )

    @property
    def explicit_languages(self) -> tuple:
        """Explicitly activated languages (empty: Kotlin by default)."""
        return self._explicit

    @property
    def languages(self) -> tuple:
        """Active languages: the explicit ones or Kotlin by default."""
        return self._explicit or (languages.DEFAULT,)

    def with_languages(self, ids) -> "Allowlist":
        """Copy that shares the lists, with other active languages."""
        clone = copy.copy(self)
        clone._explicit = tuple(ids)
        return clone

    def with_extra(self, category: str, names) -> "Allowlist":
        """Copy that also keeps the given names (with that category)."""
        clone = copy.copy(self)
        clone._plugin = dict(self._plugin)
        for name in names:
            clone._plugin.setdefault(name, category)
        return clone

    def _in_lists(self, name: str) -> str | None:
        """Category of the first list that contains the name, or None."""
        for language in self.languages:
            for category, names in self._base.get(language, ()):
                if name in names:
                    return category
        for category in _COMMON_CATEGORIES:
            if name in self._lists.get(category, {}):
                return category
        if name in self._plugin:
            return self._plugin[name]
        if name in self._extra_keep:
            return "extra"
        return None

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

    def keeps_package(self, dotted: str) -> bool:
        """True if the package path starts with an allowed prefix."""
        candidate = dotted + "."
        for language in self.languages:
            for prefix in self._package_prefixes.get(language, ()):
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
