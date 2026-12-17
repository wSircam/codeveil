"""Library packs of a chat: which are on, and the rows of the Libraries panel.

A chat keeps three lists of pack ids (chats.Chat):

- library_packs: turned on by the imports of its sends (turns.detect_packs).
- packs_on: turned on by hand in the Libraries panel.
- packs_off: turned off by hand; they stay off even if an import turns
  them on again.

The active packs are (library_packs | packs_on) - packs_off. Turning a pack
off is the safe direction: its names are obfuscated again. Turning on a pack
the code never imported keeps its names readable, also the classes of the
user that happen to share them, so the panel warns about it.

Which libraries fit a chat comes from a map of connections between
languages and libraries (languages_of): a language takes the packs of an
ecosystem (Kotlin, Java, Groovy and Android XML take "jvm", Swift takes
"swift"); a jvm library goes with Kotlin and Java unless its pack names
its languages with @languages (Kotlin only, or also XML for widgets). The panel offers only the libraries that fit the languages of
the chat's files and of the files to send.

A conflict is a name of a pack that the code of the chat declares itself
(a class Call while Retrofit has Call): while the pack is on, that name of
the user stays readable.
"""

from __future__ import annotations

from .. import languages
from ..languages import libraries
from ..core.symbols import PRIORITY_PROP

# Row states, in panel order.
STATE_IMPORTED = "imported"  # on: an import of a send turned it on
STATE_PENDING = "pending"  # on with the next send: imported by the files to send
STATE_MANUAL = "manual"  # on: turned on by hand
STATE_OFF = "off"  # turned off by hand (imported or not)
STATE_AVAILABLE = "available"  # off: never imported nor turned on
_ORDER = (STATE_IMPORTED, STATE_PENDING, STATE_MANUAL, STATE_OFF, STATE_AVAILABLE)


def ecosystem_languages() -> dict:
    """{ecosystem: sorted language ids} of the languages (or their
    variants) whose lists take the packs of that ecosystem."""
    found = {}
    for language in languages.all_languages():
        entries = list(language.lists)
        for variant in language.variants:
            entries.extend(variant.lists)
        for _category, source in entries:
            if isinstance(source, libraries.LibraryPacks):
                found.setdefault(source.ecosystem, set()).add(language.id)
    return {ecosystem: sorted(ids) for ecosystem, ids in found.items()}


# Languages a library of an ecosystem is used from when its pack has no
# @languages: code languages only. Groovy (build scripts) and Android XML
# also take the jvm packs, but a library is offered for them only when its
# pack names them (AppCompat widgets in a layout).
DEFAULT_LANGUAGES = {"jvm": ("java", "kotlin")}


def languages_of(pack, by_ecosystem=None) -> list:
    """Language ids a pack is used from: its @languages, or the default
    languages of its ecosystem (DEFAULT_LANGUAGES, else all of them); only
    languages that take the packs of that ecosystem count."""
    by_ecosystem = ecosystem_languages() if by_ecosystem is None else by_ecosystem
    every = by_ecosystem.get(pack.ecosystem, [])
    wanted = pack.languages or DEFAULT_LANGUAGES.get(pack.ecosystem) or every
    return [language for language in every if language in wanted]


def chat_languages(filenames) -> set:
    """Language ids of some file names (unknown extensions are skipped)."""
    found = set()
    for name in filenames or ():
        language = languages.by_filename(str(name or ""))
        if language is not None:
            found.add(language.id)
    return found


def known_ids(values) -> list:
    """The pack ids of values that name a built-in pack, sorted, without
    repeats; anything else is dropped."""
    known = {pack.id for pack in libraries.builtin_packs()}
    if not isinstance(values, (list, tuple, set, frozenset)):
        return []
    return sorted({value for value in values if isinstance(value, str) and value in known})


def active_packs(detected, packs_on=(), packs_off=()) -> frozenset:
    """Ids of the packs whose names count."""
    return frozenset((set(detected or ()) | set(packs_on or ())) - set(packs_off or ()))


def set_pack(packs_on, packs_off, pack_id: str, enabled: bool) -> tuple:
    """(packs_on, packs_off) after turning one pack on or off by hand.

    Turning on removes it from packs_off and adds it to packs_on; turning
    off does the reverse. A pack that an import turned on and that the user
    turns off and on again ends in packs_on, which keeps it on either way.
    """
    on, off = set(packs_on or ()), set(packs_off or ())
    if enabled:
        off.discard(pack_id)
        on.add(pack_id)
    else:
        on.discard(pack_id)
        off.add(pack_id)
    return sorted(on), sorted(off)


def declared_names(fragments) -> set:
    """Names that the code of the fragments declares (classes, functions,
    properties): the names of the user. Imported names are not declared."""
    names = set()
    for fragment in fragments or ():
        language = languages.by_filename(fragment.filename)
        if language is None or not fragment.code:
            continue
        try:
            symbols = language.scan_symbols(language.tokenize(fragment.code)) or {}
        except Exception:  # noqa: BLE001 - a block that does not lex declares nothing
            continue
        names.update(name for name, (priority, _kind) in symbols.items()
                     if priority >= PRIORITY_PROP)
    return names


def pack_names() -> set:
    """Every name of every built-in pack."""
    return set(libraries.names_of(libraries.builtin_packs()))


def conflicts(declared, packs=None) -> dict:
    """{pack id: sorted names} of the packs that share a name with the
    declared names; packs without one are left out."""
    packs = libraries.builtin_packs() if packs is None else packs
    found = {}
    declared = set(declared or ())
    for pack in packs:
        shared = sorted(declared & set(pack.names))
        if shared:
            found[pack.id] = shared
    return found


def rows(detected=(), packs_on=(), packs_off=(), pending=(), declared=(), packs=None,
         chat_langs=()) -> list:
    """Rows of the Libraries panel, one per built-in pack.

    pending: packs that the files to send import (on with the next send
    unless turned off). declared: names the code of the chat and of the
    files to send declares. chat_langs: language ids of the chat's files
    and of the files to send. Each row: {id, name, ecosystem, languages,
    fits (one of its languages is in chat_langs), names (count), verified
    (versions), state, active, imported, conflicts}. Active rows
    first (imported, then pending, then turned on by hand), then the ones
    turned off, then the rest; by name inside each group.
    """
    packs = libraries.builtin_packs() if packs is None else packs
    detected, pending = set(detected or ()), set(pending or ())
    packs_on, packs_off = set(packs_on or ()), set(packs_off or ())
    clashes = conflicts(declared, packs)
    by_ecosystem = ecosystem_languages()
    chat_langs = set(chat_langs or ())
    found = []
    for pack in packs:
        if pack.id in packs_off:
            state = STATE_OFF
        elif pack.id in detected:
            state = STATE_IMPORTED
        elif pack.id in pending:
            state = STATE_PENDING
        elif pack.id in packs_on:
            state = STATE_MANUAL
        else:
            state = STATE_AVAILABLE
        found.append({
            "id": pack.id,
            "name": pack.name,
            "ecosystem": pack.ecosystem,
            "languages": languages_of(pack, by_ecosystem),
            "fits": bool(chat_langs & set(languages_of(pack, by_ecosystem))),
            "names": len(pack.names),
            "verified": list(pack.verified),
            "state": state,
            "active": state in (STATE_IMPORTED, STATE_PENDING, STATE_MANUAL),
            "imported": pack.id in detected or pack.id in pending,
            "conflicts": clashes.get(pack.id, []),
        })
    found.sort(key=lambda row: (_ORDER.index(row["state"]), row["name"].lower()))
    return found


def catalog(packs=None) -> list:
    """Every built-in pack for the read-only list in Settings: {id, name,
    ecosystem, languages, triggers (package prefixes or module names),
    names (count), verified (versions)}, by ecosystem and name."""
    packs = libraries.builtin_packs() if packs is None else packs
    by_ecosystem = ecosystem_languages()
    return [
        {
            "id": pack.id,
            "name": pack.name,
            "ecosystem": pack.ecosystem,
            "languages": languages_of(pack, by_ecosystem),
            "triggers": list(pack.packages) or ["import " + module for module in pack.modules],
            "names": len(pack.names),
            "verified": list(pack.verified),
        }
        for pack in sorted(packs, key=lambda pack: (pack.ecosystem, pack.name.lower()))
    ]
