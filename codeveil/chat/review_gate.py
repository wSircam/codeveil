"""Review before sending, for new users.

The first REQUIRED sends that obfuscate something (new aliases or code
snippets; a plain "hello" does not count) always open the Review with what
will travel, and the user confirms there. After those the "Always review
before sending" switch can be turned off. State, app-wide, in
CODEVEIL_HOME/review_gate.json: {"obfuscated_sends": n, "always_review": bool}.
"""

from __future__ import annotations

import json
import os

GATE_FILE = "review_gate.json"
REQUIRED = 3


def _path(home) -> str:
    return os.path.join(str(home), GATE_FILE)


def load(home) -> dict:
    """{"sends", "required", "remaining", "always", "locked"}. A missing or
    broken file is a fresh start (review on, nothing counted)."""
    data = {}
    try:
        with open(_path(home), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    sends = data.get("obfuscated_sends")
    sends = sends if isinstance(sends, int) and not isinstance(sends, bool) and sends > 0 else 0
    locked = sends < REQUIRED
    always = True if locked else data.get("always_review") is not False
    return {"sends": sends, "required": REQUIRED, "remaining": max(0, REQUIRED - sends),
            "always": always, "locked": locked}


def _save(home, sends: int, always: bool) -> None:
    os.makedirs(str(home), exist_ok=True)
    path = _path(home)
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump({"obfuscated_sends": sends, "always_review": bool(always)}, handle)
    os.replace(temp, path)


def record_send(home) -> dict:
    """Counts one send that obfuscated something; returns the new state."""
    state = load(home)
    _save(home, state["sends"] + 1, state["always"])
    return load(home)


def set_always(home, always: bool) -> dict:
    """Turns the switch on or off; off is refused while locked."""
    state = load(home)
    _save(home, state["sends"], True if state["locked"] else bool(always))
    return load(home)


def obfuscated_something(snapshot: dict, result: dict) -> bool:
    """True when the send carried code or created aliases."""
    counts = ((result or {}).get("report") or {}).get("counts") or {}
    return bool((snapshot or {}).get("fragments")) or any(counts.values())
