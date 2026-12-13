"""Safe markdown of the AI response, for native (desktop) rendering.

Port of the former UI markdown parser, with a few extensions.
The input is untrusted text written by a model. The output is data, never
markup taken from the input:

- parse_markdown(text) returns a list of typed blocks (plain dicts) that a
  UI renders with its own native components.
- blocks_from_segments(segments) does the same for the segments of a
  restored response (chat/response.py): text segments are parsed and code
  segments become "code_block" blocks (the UI adds the Copy button).
- parse_response(text) splits raw text with split_segments first.
- to_rich_text(blocks) builds a small HTML subset for Qt's Text.RichText,
  always from the blocks, never from the raw input.

Block schema (every block has "type"):

    {"type": "paragraph", "spans": [span, ...]}
    {"type": "heading", "level": 1 | 2 | 3, "spans": [...]}
    {"type": "list", "ordered": bool, "start": int, "items": [[span, ...], ...]}
        ("start" is 1 for bullet lists)
    {"type": "quote", "spans": [...]}                       (extension)
    {"type": "rule"}                                        (extension)
    {"type": "table", "align": ["left" | "center" | "right" | "", ...],
     "header": [[span, ...], ...], "rows": [[[span, ...], ...], ...]}
        (extension: GFM tables; every row has as many cells as the header)
    {"type": "code_block", "lang": str, "name": str, "code": str}
        (only from segments: fenced blocks are split by response.py)

Span schema:

    {"type": "text", "text": str}
    {"type": "code", "text": str}
    {"type": "bold", "spans": [...]}
    {"type": "italic", "spans": [...]}
    {"type": "link", "href": str, "text": str}              (extension)
    {"type": "break"}

Security rules:

1. Raw HTML is never interpreted: "<b>" stays the text "<b>". Every text
   is escaped when the HTML subset is built.
2. Entities are never decoded: "&amp;" stays the text "&amp;", so tricks
   such as "&#106;avascript:" cannot build a scheme.
3. Images are never loaded: "![alt](url)" stays literal plain text (it is
   neither an image nor a link).
4. Links "[text](url)" only with http, https (with "//host") or mailto.
   Any other scheme, a relative URL, whitespace, control characters,
   quotes, angle brackets, backslashes or an href longer than MAX_HREF
   leave the whole construct as plain text. The link is never opened by
   the parser: the span keeps "href" and the UI opens it only on an
   explicit click, after checking it again with safe_href().
5. Limits so pathological input cannot hang: at most MAX_INPUT_CHARS are
   parsed (the rest is kept as plain text), lines longer than
   MAX_INLINE_LINE are not inline-parsed, bold/italic nesting stops at
   MAX_NESTING and the inline scanner has a WORK_BUDGET of steps per call
   (once spent, the remaining lines are plain text).

With extended=False the output corresponds one to one to the former UI
parser (parseMarkdown): quotes, rules and links then stay plain text.
"""

from __future__ import annotations

import re
from html import escape

MAX_INPUT_CHARS = 500_000
MAX_INLINE_LINE = 10_000
MAX_NESTING = 8
MAX_HREF = 2048
WORK_BUDGET = 1_000_000

HEADING_RE = re.compile(r"^ {0,3}(#{1,3})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
BULLET_RE = re.compile(r"^( *)[-*+][ \t]+(.*)$")
NUMBER_RE = re.compile(r"^( *)([0-9]{1,9})[.)][ \t]+(.*)$")
QUOTE_RE = re.compile(r"^ {0,3}> ?(.*)$")
RULE_RE = re.compile(r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
INDENTED_RE = re.compile(r"^[ \t]")
CODE_PADDING_RE = re.compile(r"^ .* $")
WHITESPACE_RE = re.compile(r"\s")
HREF_RE = re.compile(r"^(?:https?://[^/?#\s]+|mailto:[^\s]+)", re.IGNORECASE)
# GFM table delimiter row: | --- | :--: | ---: |
TABLE_DELIMITER_RE = re.compile(r"^ {0,3}\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$")
MAX_TABLE_COLUMNS = 40
HREF_FORBIDDEN_RE = re.compile(r"[\s\x00-\x1f\x7f<>\"'`\\]")

HEADING_TAGS = {1: "h3", 2: "h4", 3: "h5"}


class _Exhausted(Exception):
    """The inline work budget ran out."""


def safe_href(url: str) -> bool:
    """True if url may become a link (http/https with host, or mailto)."""
    if not isinstance(url, str) or not url or len(url) > MAX_HREF:
        return False
    if HREF_FORBIDDEN_RE.search(url):
        return False
    return HREF_RE.match(url) is not None


# ---------------------------------------------------------------------
# Blocks
# ---------------------------------------------------------------------


def parse_markdown(text: str, extended: bool = True) -> list:
    """Typed blocks of a markdown text (see the module docstring)."""
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    rest = ""
    if len(text) > MAX_INPUT_CHARS:
        text, rest = text[:MAX_INPUT_CHARS], text[MAX_INPUT_CHARS:]
    inline = _Inline(extended)
    blocks: list = []
    state = {"paragraph": None, "list": None, "item": None, "quote": None}

    def close() -> None:
        if state["paragraph"] is not None:
            blocks.append(
                {"type": "paragraph", "spans": inline.parse("\n".join(state["paragraph"]))}
            )
        if state["list"] is not None:
            block = state["list"]
            block["items"] = [inline.parse("\n".join(lines)) for lines in block["items"]]
            blocks.append(block)
        if state["quote"] is not None:
            blocks.append({"type": "quote", "spans": inline.parse("\n".join(state["quote"]))})
        state.update(paragraph=None, list=None, item=None, quote=None)

    lines = text.split("\n")
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if not line.strip():
            close()
            continue
        if extended and state["item"] is None and index < len(lines):
            table = _table_start(line, lines[index])
            if table is not None:
                close()
                rows = []
                index += 1
                while index < len(lines) and "|" in lines[index] and lines[index].strip():
                    rows.append(_table_cells(lines[index], len(table)))
                    index += 1
                header = _table_cells(line, len(table))
                blocks.append({
                    "type": "table", "align": table,
                    "header": [inline.parse(cell) for cell in header],
                    "rows": [[inline.parse(cell) for cell in row] for row in rows],
                })
                continue
        if extended and RULE_RE.match(line):
            close()
            blocks.append({"type": "rule"})
            continue
        quote = QUOTE_RE.match(line) if extended else None
        if quote:
            if state["quote"] is None:
                close()
                state["quote"] = []
            state["quote"].append(quote.group(1))
            continue
        if state["quote"] is not None:
            close()
        heading = HEADING_RE.match(line)
        bullet = BULLET_RE.match(line)
        number = NUMBER_RE.match(line)
        if heading:
            close()
            blocks.append(
                {"type": "heading", "level": len(heading.group(1)),
                 "spans": inline.parse(heading.group(2))}
            )
        elif bullet or number:
            ordered = not bullet
            current = state["list"]
            if state["paragraph"] is not None or (current and current["ordered"] != ordered):
                close()
            if state["list"] is None:
                state["list"] = {
                    "type": "list", "ordered": ordered,
                    "start": 1 if bullet else int(number.group(2)), "items": [],
                }
            item = [bullet.group(2) if bullet else number.group(3)]
            state["item"] = item
            state["list"]["items"].append(item)
        elif state["item"] is not None and INDENTED_RE.match(line):
            state["item"].append(line.strip())
        else:
            if state["list"] is not None:
                close()
            if state["paragraph"] is None:
                state["paragraph"] = []
            state["paragraph"].append(line)
    close()
    if rest:
        blocks.append({"type": "paragraph", "spans": _plain_spans(rest)})
    return blocks


def _split_row(line: str) -> list:
    """Cells of a table row: split on "|" (not "\\|"), outer pipes dropped."""
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|") and not text.endswith("\\|"):
        text = text[:-1]
    cells, current, i = [], [], 0
    while i < len(text):
        char = text[i]
        if char == "\\" and i + 1 < len(text) and text[i + 1] == "|":
            current.append("|")
            i += 2
            continue
        if char == "|":
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(char)
        i += 1
    cells.append("".join(current).strip())
    return cells


def _table_start(line: str, next_line: str):
    """Column alignments if line + next_line open a GFM table, else None.
    The header needs a pipe and as many cells as the delimiter row."""
    if "|" not in line or not TABLE_DELIMITER_RE.match(next_line) or "|" not in next_line:
        return None
    delimiters = _split_row(next_line)
    if len(_split_row(line)) != len(delimiters) or len(delimiters) > MAX_TABLE_COLUMNS:
        return None
    align = []
    for cell in delimiters:
        left, right = cell.startswith(":"), cell.endswith(":")
        align.append("center" if left and right else "right" if right else
                     "left" if left else "")
    return align


def _table_cells(line: str, count: int) -> list:
    """Exactly ``count`` cells: missing ones are empty, extra ones dropped."""
    cells = _split_row(line)[:count]
    return cells + [""] * (count - len(cells))


def blocks_from_segments(segments: list, extended: bool = True) -> list:
    """Blocks of restored response segments ({type: text|code, ...})."""
    blocks: list = []
    for segment in segments or []:
        if segment.get("type") == "code":
            blocks.append({
                "type": "code_block",
                "lang": str(segment.get("lang") or ""),
                "name": str(segment.get("name") or ""),
                "code": str(segment.get("code") or ""),
            })
        else:
            blocks.extend(parse_markdown(segment.get("text") or "", extended))
    return blocks


def parse_response(text: str, extended: bool = True) -> list:
    """Blocks of a raw response: fenced code is split as response.py does."""
    from ..chat.response import split_segments

    return blocks_from_segments(split_segments(text or ""), extended)


def _plain_spans(text: str) -> list:
    """Text and breaks only, without inline parsing."""
    spans: list = []
    for index, line in enumerate(text.split("\n")):
        if index:
            spans.append({"type": "break"})
        if line:
            spans.append({"type": "text", "text": line})
    return spans


# ---------------------------------------------------------------------
# Inline elements
# ---------------------------------------------------------------------


class _Inline:
    """Inline parser with a shared work budget (one per parse_markdown)."""

    def __init__(self, extended: bool) -> None:
        self.extended = extended
        self.budget = WORK_BUDGET

    def spend(self, steps: int = 1) -> None:
        self.budget -= steps
        if self.budget < 0:
            raise _Exhausted()

    def parse(self, text: str) -> list:
        output: list = []
        for index, line in enumerate(text.split("\n")):
            if index:
                output.append({"type": "break"})
            if self.budget < 0 or len(line) > MAX_INLINE_LINE:
                _add_text(output, line)
                continue
            spans: list = []
            try:
                self.parse_line(line, spans, 0)
            except _Exhausted:
                spans = []
                _add_text(spans, line)
            output.extend(spans)
        return output

    def parse_line(self, text: str, output: list, depth: int) -> None:
        plain: list = []
        i = 0
        while i < len(text):
            self.spend()
            mark = self.mark(text, i)
            if mark is None:
                plain.append(text[i])
                i += 1
                continue
            _add_text(output, "".join(plain))
            plain = []
            kind = mark["type"]
            if kind in ("code", "link"):
                output.append(mark["span"])
            elif kind == "literal":
                _add_text(output, mark["value"])
            else:
                children: list = []
                if depth + 1 >= MAX_NESTING:
                    _add_text(children, mark["value"])
                else:
                    self.parse_line(mark["value"], children, depth + 1)
                output.append({"type": kind, "spans": children})
            i = mark["end"]
        _add_text(output, "".join(plain))

    def mark(self, text: str, i: int):
        """Mark that starts at i ({type, end, ...}) or None."""
        char = text[i]
        if char == "`":
            return self.code(text, i)
        if text.startswith("**", i):
            end = self.emphasis_end(text, i + 2, "**")
            if end != -1:
                return {"type": "bold", "value": text[i + 2:end], "end": end + 2}
            return None
        if char == "*":
            end = self.emphasis_end(text, i + 1, "*")
            if end != -1:
                return {"type": "italic", "value": text[i + 1:end], "end": end + 1}
            return None
        if self.extended and char == "!" and text.startswith("[", i + 1):
            target = _bracket_target(text, i + 1)
            if target is not None:
                # Images are never loaded: kept verbatim as plain text.
                return {"type": "literal", "value": text[i:target[2]], "end": target[2]}
            return None
        if self.extended and char == "[":
            target = _bracket_target(text, i)
            if target is not None and target[0] and safe_href(target[1]):
                return {
                    "type": "link", "end": target[2],
                    "span": {"type": "link", "href": target[1], "text": target[0]},
                }
        return None

    def code(self, text: str, i: int):
        """Inline code that starts at i (same rules as the former UI parser)."""
        length = 1
        while text.startswith("`", i + length):
            length += 1
        fence = "`" * length
        self.spend()
        closing = text.find(fence, i + length)
        while closing != -1 and text.startswith("`", closing + length):
            self.spend()
            closing = text.find(fence, closing + length + 1)
        if closing == -1 or closing == i + length:
            return None
        value = text[i + length:closing]
        if CODE_PADDING_RE.match(value):
            value = value[1:-1]
        return {"type": "code", "span": {"type": "code", "text": value},
                "end": closing + length}

    def emphasis_end(self, text: str, start: int, mark: str) -> int:
        """Where an emphasis opened at start closes; -1 if it does not."""
        if start >= len(text) or WHITESPACE_RE.match(text[start]):
            return -1
        # The emphasis may open with inline code (**`name` text**): skip it
        # whole, or a backtick inside would pair with a later one.
        opening = self.code(text, start) if text[start] == "`" else None
        j = opening["end"] if opening is not None else start + 1
        while j < len(text):
            self.spend()
            if text[j] == "`":
                code = self.code(text, j)
                if code is not None:
                    j = code["end"]
                    continue
            if text.startswith(mark, j) and not WHITESPACE_RE.match(text[j - 1]):
                if mark == "**" or (
                    not text.startswith("*", j + 1) and text[j - 1] != "*"
                ):
                    return j
            j += 2 if mark == "*" and text.startswith("**", j) else 1
        return -1


def _bracket_target(text: str, i: int):
    """(label, url, end) of "[label](url)" starting at i, or None."""
    close = text.find("]", i + 1)
    if close == -1 or "[" in text[i + 1:close] or not text.startswith("(", close + 1):
        return None
    end = text.find(")", close + 2)
    if end == -1:
        return None
    return text[i + 1:close], text[close + 2:end], end + 1


def _add_text(output: list, text: str) -> None:
    if not text:
        return
    if output and output[-1]["type"] == "text":
        output[-1]["text"] += text
        return
    output.append({"type": "text", "text": text})


# ---------------------------------------------------------------------
# HTML subset for Qt (Text.RichText), built from the blocks only
# ---------------------------------------------------------------------


def _tinted(text: str, names) -> str:
    """Escaped text with every occurrence of the given names (file names the
    chat sent) wrapped in <span class="path">. Longest names win."""
    if not names or not text:
        return escape(text)
    pattern = _names_pattern(tuple(names))
    parts, last = [], 0
    for match in pattern.finditer(text):
        parts.append(escape(text[last:match.start()]))
        parts.append('<span class="path">%s</span>' % escape(match.group(0)))
        last = match.end()
    parts.append(escape(text[last:]))
    return "".join(parts)


_PATTERNS: dict = {}


def _names_pattern(names: tuple):
    pattern = _PATTERNS.get(names)
    if pattern is None:
        ordered = sorted(set(names), key=len, reverse=True)
        pattern = re.compile(r"(?<![\w/.])(?:%s)(?![\w])" % "|".join(re.escape(n) for n in ordered))
        if len(_PATTERNS) > 64:
            _PATTERNS.clear()
        _PATTERNS[names] = pattern
    return pattern


def spans_to_rich_text(spans: list, tint=()) -> str:
    """Escaped HTML subset of inline spans (b, i, tt, a, br). ``tint``: file
    names to mark with <span class="path"> (in text and inline code)."""
    parts = []
    for span in spans or []:
        kind = span.get("type")
        if kind == "text":
            parts.append(_tinted(span.get("text", ""), tint))
        elif kind == "break":
            parts.append("<br/>")
        elif kind == "code":
            parts.append("<tt>%s</tt>" % _tinted(span.get("text", ""), tint))
        elif kind == "bold":
            parts.append("<b>%s</b>" % spans_to_rich_text(span.get("spans"), tint))
        elif kind == "italic":
            parts.append("<i>%s</i>" % spans_to_rich_text(span.get("spans"), tint))
        elif kind == "link":
            href = span.get("href", "")
            label = escape(span.get("text", ""))
            if safe_href(href):
                parts.append('<a href="%s">%s</a>' % (escape(href, quote=True), label))
            else:
                parts.append(label)
    return "".join(parts)


def block_to_rich_text(block: dict, tint=()) -> str:
    """Escaped HTML subset of one block."""
    kind = block.get("type")
    if kind == "heading":
        tag = HEADING_TAGS.get(block.get("level"), "h5")
        return "<%s>%s</%s>" % (tag, spans_to_rich_text(block.get("spans"), tint), tag)
    if kind == "list":
        items = "".join(
            "<li>%s</li>" % spans_to_rich_text(item, tint) for item in block.get("items", [])
        )
        if not block.get("ordered"):
            return "<ul>%s</ul>" % items
        start = int(block.get("start", 1))
        attribute = ' start="%d"' % start if start != 1 else ""
        return "<ol%s>%s</ol>" % (attribute, items)
    if kind == "quote":
        return "<blockquote>%s</blockquote>" % spans_to_rich_text(block.get("spans"), tint)
    if kind == "rule":
        return "<hr/>"
    if kind == "table":
        return _table_rich_text(block, tint)
    if kind == "code_block":
        return "<pre>%s</pre>" % escape(block.get("code", ""))
    return "<p>%s</p>" % spans_to_rich_text(block.get("spans"), tint)


def _table_rich_text(block: dict, tint=()) -> str:
    """Escaped table for Qt rich text: header row in bold, column alignment."""
    align = block.get("align") or []

    def cell(tag, spans, column):
        side = align[column] if column < len(align) else ""
        attribute = ' align="%s"' % side if side in ("left", "center", "right") else ""
        return "<%s%s>%s</%s>" % (tag, attribute, spans_to_rich_text(spans, tint), tag)

    head = "".join(cell("th", spans, n) for n, spans in enumerate(block.get("header") or []))
    body = "".join(
        "<tr>%s</tr>" % "".join(cell("td", spans, n) for n, spans in enumerate(row))
        for row in block.get("rows") or [])
    return ('<table border="1" cellspacing="0" cellpadding="5" '
            'style="border-collapse: collapse; border-color: #8a8478;">'
            "<thead><tr>%s</tr></thead>%s</table>" % (head, body))


def to_rich_text(blocks: list, tint=()) -> str:
    """Escaped HTML subset of all blocks (never contains img or script).
    ``tint``: file names to mark with <span class="path">."""
    tint = tuple(name for name in tint or () if name)
    return "".join(block_to_rich_text(block, tint) for block in blocks or [])
