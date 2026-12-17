"""Startup diagnosis (pure rules).

If a provider, model or API key is missing, the draft chat shows an empty
state and the compose box stays disabled.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .messages import Msg, msg

GUIDE_STEPS = ("startup.step1", "startup.step2", "startup.step3")


@dataclass(frozen=True)
class Diagnosis:
    """What is missing to be able to write. `kind` is ready, no_providers,
    no_models or no_key. title/detail/button are None when ready."""

    ready: bool
    kind: str
    provider: str = ""
    title: Msg | None = None
    detail: Msg | None = None
    button: Msg | None = None


def provider_named(config, name):
    """Provider dict with that name, or None (providerNamed)."""
    for provider in (config or {}).get("providers") or []:
        if provider.get("name") == name:
            return provider
    return None


def provider_in_use(config, chosen=None):
    """Provider that would be used when sending (providerInUse).

    The one of the model chosen in the selector; if none, the one of the
    default model; if it has no models, the first provider with models.
    """
    config = config or {}
    name = (chosen or {}).get("provider") or (config.get("default_model") or {}).get("provider")
    provider = provider_named(config, name)
    if provider and (provider.get("models") or []):
        return provider
    for candidate in config.get("providers") or []:
        if candidate.get("models") or []:
            return candidate
    return None


def startup_diagnosis(config, chosen=None) -> Diagnosis:
    """What is missing to write (startupDiagnosis).

    Without config yet it does not block. A missing `key_configured`
    (older service) is taken as fine; only an explicit False is "no key".
    """
    if not config:
        return Diagnosis(True, "ready")
    providers = config.get("providers") or []
    if not providers:
        return Diagnosis(
            False, "no_providers", "",
            msg("startup.noProvidersTitle"), msg("startup.noProvidersDetail"),
            msg("startup.noProvidersButton"))
    provider = provider_in_use(config, chosen)
    if provider is None:
        first = providers[0].get("name")
        return Diagnosis(
            False, "no_models", first,
            msg("startup.noModelsTitle"), msg("startup.noModelsDetail", provider=first),
            msg("startup.noModelsButton"))
    if provider.get("key_configured") is False:
        name = provider.get("name")
        return Diagnosis(
            False, "no_key", name,
            msg("startup.noKeyTitle", provider=name), msg("startup.noKeyDetail"),
            msg("startup.noKeyButton"))
    return Diagnosis(True, "ready", provider.get("name"))


def home_notice(loose: bool, path) -> Msg | None:
    """Startup notice for a CODEVEIL_HOME that other accounts can read
    (codeveil.configuration.home_perms.loose_permissions). None when it is private."""
    if not loose:
        return None
    return msg("startup.homePermsLoose", path=str(path))


def startup_settings_target(diagnosis: Diagnosis) -> dict:
    """Where Settings opens for each missing piece (startupSettingsTarget)."""
    if diagnosis.kind == "no_providers":
        return {"section": "providers", "isNew": True}
    return {"section": "providers", "provider": diagnosis.provider,
            "key": diagnosis.kind == "no_key"}


def startup_blocked(chat, diagnosis: Diagnosis) -> bool:
    """Only the draft gets blocked (startupBlocked): a created chat keeps
    its messages and the service says what is missing when sending."""
    return bool(chat and chat.get("draft") and not diagnosis.ready)


def compose_placeholder_key(blocked: bool, chat) -> str:
    """Dictionary key of the compose box placeholder (applyStartupBox)."""
    if blocked:
        return "compose.placeholderBlocked"
    if chat and chat.get("draft"):
        return "compose.placeholderDraft"
    return "compose.placeholderChat"


def send_buttons_enabled(chat, sending: bool, blocked: bool) -> bool:
    """Review / Send enabled state (updateButtons): not archived, not
    sending, not blocked by the startup diagnosis."""
    archived = bool(chat and chat.get("status") == "archived")
    return not archived and not sending and not blocked


def startup_announcement(blocked: bool, diagnosis: Diagnosis, last):
    """Screen reader notice (announceStartup): only the changes are
    announced. `last` is the Msg announced before (None when it was the
    "ready" state). Returns (message, new_last); message is None when
    nothing changed."""
    current = diagnosis.title if blocked else None
    if current == last:
        return None, last
    return (current if current is not None else msg("startup.ready")), current
