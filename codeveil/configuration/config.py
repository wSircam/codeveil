"""Configuration: reads CODEVEIL_HOME/config.json with default values."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict

# Chat maintenance: a chat without activity is archived after
# DEFAULT_ARCHIVE_DAYS; an archived one is deleted after DEFAULT_DELETE_DAYS.
DEFAULT_ARCHIVE_DAYS = 7
DEFAULT_DELETE_DAYS = 30
MAX_DAYS = 3650
DEFAULT_API_TIMEOUT = 300


def default_home() -> Path:
    """Returns the local data folder: CODEVEIL_HOME or ~/.codeveil."""
    env_home = os.environ.get("CODEVEIL_HOME")
    if env_home:
        return Path(env_home).expanduser()
    return Path.home() / ".codeveil"


# Reasoning per model (keys reasoning_display and reasoning_effort).
# Display: hidden (not shown; it is stored anyway), final (collapsed at
# the end, default) or live (live while it answers, with streaming).
# Effort: default (nothing is sent, default), low, medium or high.
REASONING_DISPLAY = ("hidden", "final", "live")
REASONING_EFFORT = ("default", "low", "medium", "high")
DEFAULT_REASONING_DISPLAY = "final"
DEFAULT_REASONING_EFFORT = "default"


def model_reasoning(model: Any):
    """(reasoning_display, reasoning_effort) valid for a config model;
    a missing or unknown value uses the default."""
    model = model if isinstance(model, dict) else {}
    display = model.get("reasoning_display")
    effort = model.get("reasoning_effort")
    if display not in REASONING_DISPLAY:
        display = DEFAULT_REASONING_DISPLAY
    if effort not in REASONING_EFFORT:
        effort = DEFAULT_REASONING_EFFORT
    return display, effort


def find_model(config: Dict[str, Any], provider: str, model: str):
    """Dict of model `model` of provider `provider`, or None."""
    for item in (config or {}).get("providers") or []:
        if isinstance(item, dict) and str(item.get("name") or "") == provider:
            for entry in item.get("models") or []:
                if isinstance(entry, dict) and str(entry.get("id") or "") == model:
                    return entry
    return None


def model_for_page(model: Any) -> Dict[str, Any]:
    """Model for the UI: id, name and reasoning settings."""
    if isinstance(model, dict):
        ident = str(model.get("id") or "")
        name = str(model.get("name") or ident)
    else:
        ident = name = str(model or "")
    display, effort = model_reasoning(model)
    return {
        "id": ident,
        "name": name,
        "reasoning_display": display,
        "reasoning_effort": effort,
    }


def load_config(home: Path | None = None) -> Dict[str, Any]:
    """Reads CODEVEIL_HOME/config.json and returns the dict with defaults applied.

    All keys are optional. If the file does not exist or is malformed,
    only the default values are returned. The keys are providers,
    default_model, timeout, chat_archive_after_days,
    chat_delete_after_archived_days, view_access, ai_root,
    teams... Each provider in `providers` is {name, type ("openai" by
    default or "anthropic"), baseURL, models: [{id, name,
    reasoning_display, reasoning_effort}]} (see REASONING_DISPLAY and
    REASONING_EFFORT) and may carry timeout, max_tokens and stream (false
    turns streaming off for that provider). The API key
    NEVER goes here: it lives in the key store (providers/keystore.py);
    "key_storage": "file" forces its file backend.
    """
    base: Dict[str, Any] = {
        "teams": [],
        "ai_root": None,
        "chat_archive_after_days": DEFAULT_ARCHIVE_DAYS,
        "chat_delete_after_archived_days": DEFAULT_DELETE_DAYS,
        # Ask the model for a short title on the first send of a new chat.
        "auto_title": True,
        "providers": [],
        "default_model": None,
        # Seconds to wait per model call.
        "timeout": DEFAULT_API_TIMEOUT,
        # Active view-access plugins (list of names, for example
        # ["view_binding"]); None: all the registered ones.
        "view_access": None,
        # User overrides of the system instructions: {language code: text}.
        "system_instructions": {},
        # "file" forces the API key file backend; anything else: auto.
        "key_storage": None,
    }
    config_home = home if home is not None else default_home()
    config_file = config_home / "config.json"
    if not config_file.is_file():
        return base
    try:
        with open(config_file, "r", encoding="utf-8") as handle:
            user_values = json.load(handle)
    except (OSError, ValueError):
        return base
    if not isinstance(user_values, dict):
        return base
    for key, value in user_values.items():
        if key in base:
            base[key] = value
    return base


def auto_title_enabled(config: Dict[str, Any]) -> bool:
    """True unless config.json explicitly sets auto_title to false."""
    return (config or {}).get("auto_title") is not False


def maintenance_days(config: Dict[str, Any]):
    """(days to archive, days to delete archived) valid for the config;
    a missing value or one outside 1..3650 uses the default."""
    def days(key: str, default: int) -> int:
        value = (config or {}).get(key)
        if isinstance(value, bool):
            return default
        try:
            number = int(value)
        except (TypeError, ValueError):
            return default
        return number if 1 <= number <= MAX_DAYS else default

    return (
        days("chat_archive_after_days", DEFAULT_ARCHIVE_DAYS),
        days("chat_delete_after_archived_days", DEFAULT_DELETE_DAYS),
    )
