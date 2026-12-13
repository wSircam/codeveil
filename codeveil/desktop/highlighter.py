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


class CodeHighlighter(QSyntaxHighlighter):
    """Paints the precomputed ranges of a read-only code document."""

    def __init__(self, document, language: str, colors: dict):
        super().__init__(document)
        self._formats = {}
        for kind, color in (colors or {}).items():
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(str(color)))
            if kind == "comment":
                fmt.setFontItalic(True)
            if kind == "keyword":
                fmt.setFontWeight(QFont.Weight.DemiBold)
            self._formats[str(kind)] = fmt
        self._ranges = highlight(document.toPlainText(), language)
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt name)
        if not self._ranges:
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
