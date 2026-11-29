"""Traversal of the tokens of an XML block.

Follows tags, attributes and text with a stack of open tags and applies
the xml_rules rules over a sink (obfuscate or scan). Returns the
resulting text; tokens that are not names, values, text, CDATA or
comments stay the same.
"""

from __future__ import annotations

from ..core.lexer import TOKEN_COMMENT, TOKEN_IDENT, TOKEN_PUNCT, TOKEN_STRING, TOKEN_WS
from . import xml_rules as rules
from .xml_lexer import TOKEN_CDATA, TOKEN_TEXT

CDATA_OPEN = "<![CDATA["
CDATA_CLOSE = "]]>"


def tag_attributes(tokens, start: int) -> dict:
    """name -> body (without quotes) of the attributes of the tag that
    starts at tokens[start] (right after the name)."""
    attributes = {}
    name = None
    index = start
    while index < len(tokens):
        token = tokens[index]
        if token.type == TOKEN_PUNCT and token.text in (">", "<"):
            break
        if token.type == TOKEN_IDENT:
            name = token.text
        elif token.type == TOKEN_STRING and name is not None:
            attributes.setdefault(name, _split_quotes(token.text)[1])
            name = None
        index += 1
    return attributes


def _split_quotes(text: str):
    """(quote, body, closed) of an XML STRING."""
    quote = text[:1]
    if len(text) >= 2 and text.endswith(quote):
        return quote, text[1:-1], True
    return quote, text[1:], False


def root(tokens) -> str:
    """Name of the root tag of the document, or ""."""
    for index, token in enumerate(tokens[:-1]):
        if token.type == TOKEN_PUNCT and token.text == "<":
            following = tokens[index + 1]
            if following.type == TOKEN_IDENT:
                return following.text
    return ""


class Traversal:
    """State of the traversal of an XML block."""

    def __init__(self, sink):
        self.sink = sink
        self.stack = []
        self.in_tag = False
        self.expecting_name = False
        self.closing = False
        self.tag = None
        self.parent = None
        self.attribute = None
        self.attributes = {}
        self.previous = None

    def traverse(self, tokens) -> str:
        out = []
        for index, token in enumerate(tokens):
            out.append(self._token(tokens, index, token))
            if token.type != TOKEN_WS:
                self.previous = token
        return "".join(out)

    def _token(self, tokens, index, token) -> str:
        token_type, text = token.type, token.text
        if token_type == TOKEN_PUNCT:
            return self._punctuation(text)
        if token_type == TOKEN_IDENT and self.in_tag:
            return self._name(tokens, index, text)
        if token_type == TOKEN_STRING and self.in_tag:
            return self._attribute_value(text)
        if token_type == TOKEN_TEXT:
            parent = self.stack[-2] if len(self.stack) >= 2 else None
            tag = self.stack[-1] if self.stack else None
            return rules.value(text, None, tag, parent, {}, self.sink)
        if token_type == TOKEN_CDATA:
            return self._cdata(text)
        if token_type == TOKEN_COMMENT:
            return self.sink.comment(text)
        return text

    def _punctuation(self, text: str) -> str:
        if text == "<":
            self.in_tag = True
            self.expecting_name = True
            self.closing = False
            self.tag = None
            self.attribute = None
        elif text == "/" and self.expecting_name:
            self.closing = True
        elif text == ">" and self.in_tag:
            self._end_tag()
        return text

    def _end_tag(self) -> None:
        self_closing = (
            self.previous is not None
            and self.previous.type == TOKEN_PUNCT
            and self.previous.text == "/"
        )
        if self.tag and not self.closing and not self_closing:
            self.stack.append(self.tag)
        self.in_tag = False
        self.expecting_name = False

    def _name(self, tokens, index, text: str) -> str:
        if not self.expecting_name:
            self.attribute = text
            return rules.attribute_name(text, self.sink)
        self.expecting_name = False
        self.tag = text
        if self.closing:
            if text in self.stack:
                del self.stack[len(self.stack) - 1 - self.stack[::-1].index(text):]
        else:
            self.parent = self.stack[-1] if self.stack else None
            self.attributes = tag_attributes(tokens, index + 1)
        return rules.tag_name(text, self.sink)

    def _attribute_value(self, text: str) -> str:
        quote, body, closed = _split_quotes(text)
        attribute = self.attribute or ""
        self.attribute = None
        new = rules.value(
            body, attribute, self.tag, self.parent, self.attributes, self.sink
        )
        return quote + new + (quote if closed else "")

    def _cdata(self, text: str) -> str:
        if not text.endswith(CDATA_CLOSE) or len(text) < len(CDATA_OPEN) + 3:
            body = text[len(CDATA_OPEN):]
            if not rules.has_alnum(body):
                return text
            return CDATA_OPEN + self.sink.string(body)
        body = text[len(CDATA_OPEN):-len(CDATA_CLOSE)]
        if not rules.has_alnum(body):
            return text
        return CDATA_OPEN + self.sink.string(body) + CDATA_CLOSE


def traverse(tokens, sink) -> str:
    """Apply the XML rules to the tokens with the given sink."""
    return Traversal(sink).traverse(tokens)
