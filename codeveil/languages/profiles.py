"""Chat profiles: which languages a chat accepts (chosen when it is created).

A profile groups the languages that go together in a project: on
Android, Kotlin and the XML layouts; on iOS, Swift. The profile is set
when the chat is created and never changed afterwards. It decides:
- which extensions are accepted in a submission (the rest are an error
  that cannot be forced);
- which base allowlist lists may be activated (never those of a
  language outside the profile);
- how the submission is described in the API mode system message.

To add a profile: create its Profile here (or in another module) and
call register() in _load(). The languages it names must be in the
language registry (codeveil/languages). Nothing else needs touching:
the service, the UI and the validation read the registry.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import by_filename, by_id as language_by_id, extension

DEFAULT = "android"


@dataclass(frozen=True)
class Profile:
    """A chat profile: stable id, display name and languages."""

    id: str
    name: str
    # Language ids from the registry, in order (the first is the main one).
    languages: tuple
    # System message pieces (the prompt.systemApi i18n message): how the languages
    # are named, the block tags, an example of a new file and extra
    # profile-specific rule lines. They are prompt text and stay as is.
    system_languages: str
    system_tags: str
    system_example: str
    system_extra: tuple = ()

    def extensions(self) -> list:
        """Accepted extensions, in the order of their languages."""
        return [ext for ident in self.languages for ext in language_by_id(ident).extensions]

    def accepts(self, filename: str) -> bool:
        """True if the file belongs to a language of the profile."""
        language = by_filename(filename)
        return language is not None and language.id in self.languages

    def not_allowed_message(self, filename: str) -> str:
        """Clear error for a file outside the profile (without the name)."""
        return "this chat is %s: %s is not allowed (accepts %s)" % (
            self.name,
            extension(filename) or "a file without extension",
            ", ".join(self.extensions()),
        )


ANDROID = Profile(
    id="android",
    name="Android (Kotlin, Java, Gradle + XML)",
    languages=("kotlin", "java", "groovy", "xml"),
    system_languages="Kotlin, Java, Gradle scripts and Android XML layouts",
    system_tags="kotlin, java, groovy or xml",
    system_example="NEW_language, NEW_Cls.kt or @+id/NEW_tv_notice",
    system_extra=(
        "- Android resources appear as res_id_N, res_string_N,"
        " res_layout_N, etc. (in View Binding they look like resIdN and"
        " ResLayoutNBinding). Use them exactly as they are.",
    ),
)

IOS = Profile(
    id="ios",
    name="iOS (Swift)",
    languages=("swift",),
    system_languages="Swift",
    system_tags="swift",
    system_example="NEW_language or NEW_Cls.swift",
)

_REGISTRY = {}


def register(profile: Profile) -> None:
    """Add a profile (stable registration order)."""
    for ident in profile.languages:
        if language_by_id(ident) is None:
            raise ValueError("profile with unknown language: %s" % ident)
    _REGISTRY[profile.id] = profile


def all_profiles() -> list:
    """Registered profiles in stable order."""
    return list(_registry().values())


def by_id(identifier: str):
    """Profile by id, or None."""
    return _registry().get((identifier or "").strip().lower())


def default() -> Profile:
    """The default profile (Android)."""
    return _registry()[DEFAULT]


def for_chat(chat) -> Profile:
    """Profile of a chat; the default one if the field is missing or unknown."""
    return by_id(getattr(chat, "profile", "")) or default()


def for_config() -> list:
    """List for the configuration view: [{id, name, extensions}]."""
    return [
        {"id": profile.id, "name": profile.name, "extensions": profile.extensions()}
        for profile in _registry().values()
    ]


def _load() -> None:
    """Register the bundled profiles (Android first)."""
    register(ANDROID)
    register(IOS)


def _registry() -> dict:
    """The registry, loaded on first use: language discovery imports
    this module before every language is registered."""
    if not _REGISTRY:
        _load()
    return _REGISTRY
