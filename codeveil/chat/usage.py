"""Usage log: every token the AI calls spent, kept apart from the chats.

CODEVEIL_HOME/usage.jsonl gets one JSON line per call that reported usage:

    {"at": ISO time, "provider": name, "model": id, "kind": "send" | "title"
     | "seed", "input": int, "output": int}

It is append-only: deleting, archiving, editing (dropped turns) or forking a
chat never takes anything out, so the totals are what was really spent,
not what the loaded chats hold. Only counts, model names and times are
stored: never code, messages or chat ids.

The first time the log is needed and the file does not exist, it is seeded
once from the per-response tokens the saved chats already hold (kind
"seed"), so the usage before this feature is not lost.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone

USAGE_FILE = "usage.jsonl"
SEED_MARK = {"seeded": True}

_lock = threading.Lock()


# Days listed in the per-day view (the newest ones).
DAYS_SHOWN = 60


def _local_day(stamp: str) -> str:
    """YYYY-MM-DD of an ISO UTC stamp in local time ("" when unreadable)."""
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return ""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone().strftime("%Y-%m-%d")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _count(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else -1


class UsageLog:
    """Append-only usage log of a CODEVEIL_HOME."""

    def __init__(self, home, chats_source=None):
        self.path = os.path.join(str(home), USAGE_FILE)
        # Callable returning the saved chats (chat objects) for the seed.
        self._chats_source = chats_source

    # -- writing ---------------------------------------------------------------
    def record(self, provider: str, model: str, tokens, kind: str = "send") -> bool:
        """Appends one call; False (nothing written) without valid counts."""
        tokens = tokens if isinstance(tokens, dict) else {}
        tokens_in, tokens_out = _count(tokens.get("input")), _count(tokens.get("output"))
        if tokens_in < 0 or tokens_out < 0:
            return False
        entry = {"at": _now(), "provider": str(provider or ""), "model": str(model or ""),
                 "kind": kind, "input": tokens_in, "output": tokens_out}
        with _lock:
            self._seed_locked()
            self._append_locked([entry])
        return True

    def _append_locked(self, entries) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as handle:
            for entry in entries:
                handle.write(json.dumps(entry, ensure_ascii=True, sort_keys=True) + "\n")

    def _seed_locked(self) -> None:
        """Once, when the file does not exist: the tokens the saved chats hold."""
        if os.path.exists(self.path):
            return
        entries = [dict(SEED_MARK)]
        for chat in self._seed_chats():
            entries.extend(_chat_entries(chat))
        self._append_locked(entries)

    def _seed_chats(self) -> list:
        if self._chats_source is None:
            return []
        try:
            return list(self._chats_source())
        except Exception:
            return []

    # -- reading ---------------------------------------------------------------
    def entries(self) -> list:
        """Every call in the log (seeding it first if needed); broken lines
        are skipped."""
        with _lock:
            self._seed_locked()
            try:
                with open(self.path, encoding="utf-8") as handle:
                    lines = handle.readlines()
            except OSError:
                return []
        entries = []
        for line in lines:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if not isinstance(entry, dict) or "input" not in entry:
                continue
            if _count(entry.get("input")) < 0 or _count(entry.get("output")) < 0:
                continue
            entries.append(entry)
        return entries

    def summary(self) -> dict:
        """{"models": [{provider, model, calls, input, output}] (most tokens
        first), "days" / "months": [{period, calls, input, output}] (newest
        first, local time; at most DAYS_SHOWN days), "total": {calls, input,
        output}, "since": first time or ""}."""
        models = {}
        days, months = {}, {}
        total = {"calls": 0, "input": 0, "output": 0}
        since = ""
        for entry in self.entries():
            key = (str(entry.get("provider") or ""), str(entry.get("model") or ""))
            row = models.setdefault(key, {"provider": key[0], "model": key[1],
                                          "calls": 0, "input": 0, "output": 0})
            for target in (row, total):
                target["calls"] += 1
                target["input"] += entry["input"]
                target["output"] += entry["output"]
            at = str(entry.get("at") or "")
            if at and (not since or at < since):
                since = at
            day = _local_day(at)
            if day:
                for table, period in ((days, day), (months, day[:7])):
                    slot = table.setdefault(period, {"period": period, "calls": 0,
                                                     "input": 0, "output": 0})
                    slot["calls"] += 1
                    slot["input"] += entry["input"]
                    slot["output"] += entry["output"]
        ordered = sorted(models.values(), key=lambda r: (-(r["input"] + r["output"]),
                                                         r["provider"], r["model"]))
        return {"models": ordered, "total": total, "since": since,
                "days": [days[k] for k in sorted(days, reverse=True)][:DAYS_SHOWN],
                "months": [months[k] for k in sorted(months, reverse=True)]}


def _chat_entries(chat) -> list:
    """Seed entries of one saved chat: each response with tokens (and its
    model) and each automatic title (counted under the chat's first model)."""
    entries = []
    first_model = None
    for turn in getattr(chat, "turns", []) or []:
        meta = turn.meta or {}
        if turn.role == "response":
            provider, model = str(meta.get("provider") or ""), str(meta.get("model") or "")
            if first_model is None:
                first_model = (provider, model)
            tokens = meta.get("tokens")
            if isinstance(tokens, dict) and _count(tokens.get("input")) >= 0 \
                    and _count(tokens.get("output")) >= 0:
                entries.append({"at": str(turn.at or ""), "provider": provider, "model": model,
                                "kind": "seed", "input": tokens["input"],
                                "output": tokens["output"]})
    for turn in getattr(chat, "turns", []) or []:
        tokens = (turn.meta or {}).get("tokens_title") if turn.role == "message" else None
        if isinstance(tokens, dict) and _count(tokens.get("input")) >= 0 \
                and _count(tokens.get("output")) >= 0:
            provider, model = first_model or ("", "")
            entries.append({"at": str(turn.at or ""), "provider": provider, "model": model,
                            "kind": "seed", "input": tokens["input"], "output": tokens["output"]})
    discarded = getattr(chat, "discarded_tokens", None) or {}
    if discarded:
        provider, model = first_model or ("", "")
        entries.append({"at": str(getattr(chat, "updated", "") or ""), "provider": provider,
                        "model": model, "kind": "seed",
                        "input": int(discarded.get("input", 0)),
                        "output": int(discarded.get("output", 0))})
    return entries
