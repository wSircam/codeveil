"""Shared pieces of the stack trace formats (see the package docstring)."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

CONST_SHAPE_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
# First route segments that stay as is (the Kotlin/Java rule of code blocks).
FIRST_SEGMENTS = frozenset(("com", "org", "io", "net", "mx", "dev", "app"))


def shape_kind(word: str) -> str:
    """Kind by shape, without code context (simple decision)."""
    if "_" in word and CONST_SHAPE_RE.match(word):
        return "CONST"
    if word[:1].isupper():
        return "Cls"
    return "prop"


@dataclass
class TraceContext:
    """What a format needs: the chat's map, the allowlist, and protect(),
    which sets a finished piece aside so the later prose passes (network
    values, terms, words) leave it as it is."""

    mapping: object
    allowlist: object
    protect: Callable[[str], str]

    def alias(self, name: str, kind: str = "shape") -> str:
        """One name: kept by the allowlist, an alias already, or its alias
        (kind "shape" picks Cls/prop/CONST by shape)."""
        if (not name or name.isdigit() or self.allowlist.keeps(name)
                or self.mapping.is_alias(name)):
            return name
        return self.mapping.ensure_symbol(name, shape_kind(name) if kind == "shape" else kind)


class TraceFormat(Protocol):
    """One stack trace format. apply() finds the format's own lines in the
    text (that is how it is detected: no match, no change), protects the
    platform parts as written and aliases the project's names."""

    name: str

    def apply(self, text: str, ctx: TraceContext) -> str:
        ...
