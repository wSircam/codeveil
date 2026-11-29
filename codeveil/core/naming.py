"""Naming an AI NEW_ name with its real name.

The AI invents new names with the NEW_ prefix (NEW_job). The human
chooses the real name (drainJob) and the tool records it in the chat map
as one more symbol whose alias is the same NEW_x:

    mapping.symbols["drainJob"] = {"alias": "NEW_job", "kind": "prop"}

This way the round trip stays consistent without touching obfuscation:
- the saved responses (obfuscated on disk) and the future ones are
  restored with drainJob, because NEW_job is already a known alias;
- human code or message with drainJob goes out as NEW_job
  (ensure_symbol returns the stored alias): drainJob never travels;
- if the human still sends NEW_job (did not rename it in their project),
  it travels as it is and the round-trip check treats it as equivalent.

Validations: NEW_x with a valid shape and not yet named; the real name
is an ASCII identifier that does not start with NEW_, does not have an
alias shape, is not a reserved word nor a name the allowlist leaves in
the clear (it would travel unobfuscated), is not a sensitive term and is
not already in the map (with another alias).
"""

from __future__ import annotations

import re

from .allowlist import NEW_NAME_RE
from ..chat.chats import ChatError
from ..errors import ErrorCode
from .textproc import Options, _shape_kind

IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
MAX_LENGTH = 120


def validate(chat, new: str, real: str, allowlist=None) -> str:
    """Returns the clean real name or raises ChatError with a clear
    message for the page."""
    new = (new or "").strip()
    real = (real or "").strip()
    mapping = chat.mapping
    if not NEW_NAME_RE.match(new):
        raise ChatError(ErrorCode.INVALID_NEW_NAME, "invalid NEW_ name")
    already = mapping.assigned_new_names().get(new)
    if already is not None:
        raise ChatError(
            ErrorCode.NEW_NAME_ALREADY_NAMED,
            "%s already has a real name: %s" % (new, already),
            {"new_name": new})
    if not real:
        raise ChatError(ErrorCode.REAL_NAME_REQUIRED, "type the real name")
    if len(real) > MAX_LENGTH or not IDENT_RE.match(real):
        raise ChatError(
            ErrorCode.INVALID_REAL_NAME,
            "invalid real name: only letters, digits and _, not starting with a digit"
        )
    if real.startswith("NEW_"):
        raise ChatError(
            ErrorCode.REAL_NAME_STARTS_WITH_NEW,
            "the real name cannot start with NEW_")
    if mapping.is_alias(real):
        raise ChatError(
            ErrorCode.REAL_NAME_ALIAS_SHAPE,
            "the real name has an alias shape (%s)" % real, {"name": real})
    if real in mapping.symbols:
        raise ChatError(
            ErrorCode.REAL_NAME_IN_USE,
            "%s is already a name in the chat (alias %s)"
            % (real, mapping.symbols[real]["alias"]),
            {"name": real, "alias": mapping.symbols[real]["alias"]})
    terms = [t.lower() for t in list(chat.terms) + list(mapping.terms) if t]
    if any(t in real.lower() for t in terms):
        raise ChatError(
            ErrorCode.REAL_NAME_HAS_TERM, "the real name contains a sensitive term")
    if allowlist is None:
        from ..chat.turns import _build_allowlist

        allowlist = _build_allowlist(chat, Options())
    category = allowlist.category_of(real)
    if category == "keywords":
        raise ChatError(
            ErrorCode.REAL_NAME_RESERVED_WORD,
            "%s is a reserved word of the language" % real, {"name": real})
    if allowlist.keeps(real):
        raise ChatError(
            ErrorCode.REAL_NAME_PUBLIC,
            "%s is a public name (%s): it would travel unobfuscated; choose another"
            % (real, category or "allowlist"),
            {"name": real, "category": category or "allowlist"})
    return real


def name_new(chat, new: str, real: str, allowlist=None) -> str:
    """Validates and records NEW_x -> real in the chat map. If NEW_x was
    marked as ignored, it stops being so (it has a name now). It does
    not save: the caller does. Returns the real name."""
    real = validate(chat, new, real, allowlist)
    new = new.strip()
    chat.mapping.assign_new_name(real, new, _shape_kind(real))
    if new in chat.resolved_new:
        chat.resolved_new.remove(new)
    return real
