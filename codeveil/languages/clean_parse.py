"""Clean-parse checks shared by the C-like language modules.

parses_cleanly(tokens, block_comment) is the building block of the
optional Language.parses_cleanly hook: no unterminated string or block
comment and balanced brackets. It only looks at the token stream of the
language's own lexer, so each language decides which lexer feeds it.
"""

from __future__ import annotations

from ..core.lexer import TOKEN_COMMENT, TOKEN_PUNCT, TOKEN_STRING

_PAIRS = {")": "(", "]": "[", "}": "{"}


def _string_closed(text: str) -> bool:
    """True if a STRING token ends with its own delimiter (also raw
    strings with hash marks, triple quotes and Swift regex literals
    /.../ and #/.../#)."""
    hashes = len(text) - len(text.lstrip("#"))
    body = text[hashes:]
    if hashes:
        if not body.endswith("#" * hashes):
            return False
        body = body[:-hashes]
    if body.startswith("/"):
        return len(body) >= 2 and body.endswith("/")
    for quote in ('"""', "'''"):
        if body.startswith(quote):
            return len(body) >= 6 and body.endswith(quote)
    quote = body[:1]
    if quote not in ('"', "'") or len(body) < 2 or not body.endswith(quote):
        return False
    escapes = len(body[:-1]) - len(body[:-1].rstrip("\\"))
    return escapes % 2 == 0 or hashes > 0


def parses_cleanly(tokens, block_comment=("/*", "*/")) -> bool:
    """True if every string and block comment is closed and (), [] and {}
    are balanced."""
    opening, closing = block_comment
    stack = []
    for token in tokens:
        if token.type == TOKEN_STRING:
            if not _string_closed(token.text):
                return False
        elif token.type == TOKEN_COMMENT:
            if token.text.startswith(opening) and (
                len(token.text) < len(opening) + len(closing)
                or not token.text.endswith(closing)
            ):
                return False
        elif token.type == TOKEN_PUNCT:
            if token.text in "([{":
                stack.append(token.text)
            elif token.text in _PAIRS:
                if not stack or stack.pop() != _PAIRS[token.text]:
                    return False
    return not stack
