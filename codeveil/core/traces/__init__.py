"""Stack traces pasted in the message, one parser per trace format.

A trace is pasted in the prose like any other text; each registered format
looks for its own frame lines and leaves the rest alone, so nothing needs
to be picked by hand. The format is per runtime, not per language: Java,
Kotlin and Android share the JVM format. To support a new runtime, add a
module with a TraceFormat and list it in FORMATS.
"""

from __future__ import annotations

from .base import TraceContext, TraceFormat
from .jvm import JvmFormat
from .swift import SwiftFormat

# Order matters only where two formats could read the same line; each
# format's finished pieces are protected, so a later one skips them.
FORMATS: tuple = (SwiftFormat(), JvmFormat())


def apply_stack_traces(text: str, mapping, allowlist, protect, formats=FORMATS) -> str:
    """Run every registered format over the prose text."""
    ctx = TraceContext(mapping, allowlist, protect)
    for trace_format in formats:
        text = trace_format.apply(text, ctx)
    return text


__all__ = ["FORMATS", "TraceContext", "TraceFormat", "apply_stack_traces"]
