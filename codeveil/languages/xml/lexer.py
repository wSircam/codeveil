"""Lossless lexer for XML (Android layouts and resources).

Token types: WS, COMMENT (<!-- -->), STRING (quoted attribute value,
quotes included), IDENT (full tag or attribute name, with namespace and
dots: android:text, com.x.View), PUNCT, TEXT (text between tags without
the whitespace at the ends), CDATA (<![CDATA[ ]]>) and DECL (<?xml ?>,
<!DOCTYPE >). Entities (&amp;) stay inside TEXT or STRING.

Invariant: "".join(t.text for t in tokenize(s)) == s for ANY s, even
invalid XML. It never raises: whatever is not recognized comes out as a
one-character PUNCT, and an unterminated comment, CDATA or value runs to
the end.
"""

from __future__ import annotations

from ...core.lexer import (
    TOKEN_COMMENT,
    TOKEN_IDENT,
    TOKEN_PUNCT,
    TOKEN_STRING,
    TOKEN_WS,
    WS_CHARS,
    Token,
)

TOKEN_TEXT = "TEXT"
TOKEN_CDATA = "CDATA"
TOKEN_DECL = "DECL"

NAME_EXTRA = "_:.-"


def _name_start(char: str) -> bool:
    return char.isalpha() or char in "_:"


def _name_char(char: str) -> bool:
    return char.isalnum() or char in NAME_EXTRA


def tokenize(source: str) -> list:
    """Tokenize source losslessly and without raising."""
    tokens = []
    position = 0
    length = len(source)
    in_tag = False
    while position < length:
        if in_tag:
            position, in_tag = _tag_token(source, position, tokens)
        else:
            position, in_tag = _content_token(source, position, tokens)
    return tokens


def _until(source: str, start: int, closing: str) -> int:
    """Position after closing, or the end if it does not appear."""
    end = source.find(closing, start)
    if end == -1:
        return len(source)
    return end + len(closing)


def _skip_doctype(source: str, start: int) -> int:
    """<!...> with an internal [ ] subset and quotes; unterminated: end."""
    depth = 0
    position = start + 2
    length = len(source)
    while position < length:
        char = source[position]
        if char in "\"'":
            close = source.find(char, position + 1)
            position = length if close == -1 else close + 1
            continue
        if char == "[":
            depth += 1
        elif char == "]":
            depth = max(0, depth - 1)
        elif char == ">" and depth == 0:
            return position + 1
        position += 1
    return length


def _content_token(source: str, position: int, tokens: list):
    """One token outside a tag; returns (position, in_tag)."""
    if source.startswith("<!--", position):
        end = _until(source, position + 4, "-->")
        tokens.append(Token(TOKEN_COMMENT, source[position:end]))
        return end, False
    if source.startswith("<![CDATA[", position):
        end = _until(source, position + 9, "]]>")
        tokens.append(Token(TOKEN_CDATA, source[position:end]))
        return end, False
    if source.startswith("<?", position):
        end = _until(source, position + 2, "?>")
        tokens.append(Token(TOKEN_DECL, source[position:end]))
        return end, False
    if source.startswith("<!", position):
        end = _skip_doctype(source, position)
        tokens.append(Token(TOKEN_DECL, source[position:end]))
        return end, False
    if source[position] == "<":
        tokens.append(Token(TOKEN_PUNCT, "<"))
        following = source[position + 1:position + 2]
        if following == "/" or (following and _name_start(following)):
            return position + 1, True
        return position + 1, False
    end = source.find("<", position)
    if end == -1:
        end = len(source)
    _text_tokens(source[position:end], tokens)
    return end, False


def _text_tokens(chunk: str, tokens: list) -> None:
    """Text: end whitespace apart and the center as TEXT."""
    core = chunk.strip(WS_CHARS)
    if not core:
        tokens.append(Token(TOKEN_WS, chunk))
        return
    start = chunk.index(core[0])
    end = start + len(core)
    if start:
        tokens.append(Token(TOKEN_WS, chunk[:start]))
    tokens.append(Token(TOKEN_TEXT, core))
    if end < len(chunk):
        tokens.append(Token(TOKEN_WS, chunk[end:]))


def _tag_token(source: str, position: int, tokens: list):
    """One token inside a tag; returns (position, in_tag)."""
    char = source[position]
    length = len(source)
    if char in WS_CHARS:
        end = position
        while end < length and source[end] in WS_CHARS:
            end += 1
        tokens.append(Token(TOKEN_WS, source[position:end]))
        return end, True
    if _name_start(char):
        end = position + 1
        while end < length and _name_char(source[end]):
            end += 1
        tokens.append(Token(TOKEN_IDENT, source[position:end]))
        return end, True
    if char in "\"'":
        close = source.find(char, position + 1)
        end = length if close == -1 else close + 1
        tokens.append(Token(TOKEN_STRING, source[position:end]))
        return end, True
    if char == "<":
        return position, False
    tokens.append(Token(TOKEN_PUNCT, char))
    return position + 1, char != ">"
