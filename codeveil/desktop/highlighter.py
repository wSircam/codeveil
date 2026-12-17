"""Syntax colors for the code blocks of the chat (QSyntaxHighlighter).

The ranges come from codeveil.rendering.highlight (the language's own
lexer over the whole block, so block comments and multi-line strings are
right); this class only paints them, line by line, with the colors the QML
passes from the theme. One highlighter lives on each code block's
document and is replaced when the language or the theme changes.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

from ..rendering.highlight import highlight
from ..ui_logic.attachments import _MARKER_RE


class CodeHighlighter(QSyntaxHighlighter):
    """Paints the precomputed ranges of a read-only code document."""

    def __init__(self, document, language: str, colors: dict, marks=None):
        super().__init__(document)
        self._formats = {}
        for kind, color in (colors or {}).items():
            fmt = QTextCharFormat()
            if kind == "leak":
                # A leak keeps its syntax color, on a red background, bold.
                fmt.setBackground(QColor(str(color)))
                fmt.setFontWeight(QFont.Weight.Bold)
                self._formats[str(kind)] = fmt
                continue
            fmt.setForeground(QColor(str(color)))
            if kind == "comment":
                fmt.setFontItalic(True)
            if kind == "keyword":
                fmt.setFontWeight(QFont.Weight.DemiBold)
            self._formats[str(kind)] = fmt
        # The //@ai line between two pieces of a file (as it travels): dim
        # text on a gray band, so the cut shows in Before / After.
        marker = QTextCharFormat()
        marker.setForeground(QColor(str((colors or {}).get("comment", "#888888"))))
        band = QColor(str((colors or {}).get("comment", "#888888")))
        band.setAlpha(48)
        marker.setBackground(band)
        self._marker = marker
        self._ranges = highlight(document.toPlainText(), language)
        # Extra spans [(start, length)] painted over the syntax colors with
        # the "leak" format (the leaks of the send preview).
        self._marks = sorted((int(m[0]), int(m[1])) for m in (marks or []) if len(m) >= 2)
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt name)
        if _MARKER_RE.match(text):
            self.setFormat(0, len(text), self._marker)
            return
        start = self.currentBlock().position()
        end = start + len(text)
        for position, length, kind in self._ranges:
            if position >= end:
                break
            if position + length <= start:
                continue
            fmt = self._formats.get(kind)
            if fmt is None:
                continue
            first = max(position, start)
            last = min(position + length, end)
            self.setFormat(first - start, last - first, fmt)
        mark = self._formats.get("leak")
        if mark is None:
            return
        for position, length in self._marks:
            if position >= end:
                break
            if position + length <= start:
                continue
            first = max(position, start)
            last = min(position + length, end)
            for offset in range(first - start, last - start):
                merged = QTextCharFormat(self.format(offset))
                merged.merge(mark)
                self.setFormat(offset, 1, merged)
