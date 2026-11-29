"""Rendering helpers for native (desktop) UIs: safe markdown of responses."""

from .markdown import (
    blocks_from_segments,
    parse_markdown,
    parse_response,
    safe_href,
    to_rich_text,
)

__all__ = [
    "blocks_from_segments",
    "parse_markdown",
    "parse_response",
    "safe_href",
    "to_rich_text",
]
