"""Translatable message reference returned by the UI logic."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Msg:
    """A dictionary key and its `{placeholder}` params; never translated here.

    A param value may itself be a `Msg` (translate the inner one first).
    """

    key: str
    params: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        """Plain dict form for a bridge: {"key": ..., "params": {...}}."""
        return {"key": self.key, "params": {
            name: value.as_dict() if isinstance(value, Msg) else value
            for name, value in self.params.items()}}


def msg(key: str, **params) -> Msg:
    """Shorthand constructor: msg("range.bounds", total=3)."""
    return Msg(key, params)
