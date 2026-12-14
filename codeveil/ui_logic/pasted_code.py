"""Code pasted into the message box (the composer offers a snippet).

The message goes to the model with the prose rules only (textproc): names
with an identifier shape are replaced, but string literals, comments and
plain lowercase names travel as they are. Code belongs in a snippet, where
the language lexer obfuscates all of it. These pure helpers find code in
a text so the composer can offer the conversion, and so a direct send of
a message that holds code goes through the Review first.

Detection is conservative: a normal message must not trigger it.

- A fenced block (```lang ... ```) is always code.
- Otherwise the text is split into lines and each one is classified:
  strong (a declaration, an import, a line ending in ; { } or a lone
  closing bracket, a comment line, an assignment or a call), weak (an
  indented line with code punctuation), prose (a sentence: several words,
  no code punctuation) or neutral (stack trace and log lines). The code
  is the longest run of strong, weak and blank lines with at least
  MIN_LINES non-blank lines, MIN_STRONG strong ones and a strong share of
  at least half.

The language is only a guess to preselect the snippet dialog: the fence
tag wins, then keyword scores per language with a clear winner, else ""
(the dialog keeps its own preselection).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MIN_LINES = 3
MIN_STRONG = 2
# Only the start of a very large paste is classified (cost bound).
SCAN_LIMIT = 256 * 1024

FENCE_RE = re.compile(r"(?m)^[ \t]*(```|~~~)[ \t]*([\w+#.-]*)[^\n]*\n(.*?)\n[ \t]*\1[ \t]*$",
                      re.DOTALL)

_COMMENT_RE = re.compile(r"^(//|/\*|\*/|\*\s|\*$|<!--)")
_STACK_RE = re.compile(
    r"^(at\s+[\w.$<>/]+\(.*\)$|Caused by:|\.\.\.\s*\d+\s+more$|"
    r"[\w.]+(Exception|Error)(:|$)|Exception in thread|"
    r"\d+\s+[\w.]+\s+0x[0-9a-fA-F]+|"
    r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2})")
_KEYWORD_RE = re.compile(
    r"^(import\s+[\w.]+(\.\*)?;?$|package\s+[\w.]+;?$|"
    r"(@\w+(\(.*\))?\s+)*"
    r"((public|private|protected|internal|open|abstract|final|static|override|"
    r"sealed|data|inline|suspend|lateinit|fileprivate|mutating|async)\s+)*"
    r"(class|interface|enum|object|struct|protocol|extension|fun|func|def|val|var|let|const|"
    r"void|typealias|init|deinit)\b[\s(<]|"
    r"(return|throw|guard|switch|when|case|default|else|try|catch|finally|do|"
    r"if|for|while|repeat)\b.*[({:;)]$|"
    r"@\w+(\(.*\))?$|#(include|import|define|if|endif|else|pragma)\b|<\?xml|</?[A-Za-z][\w:.-]*[\s/>]|"
    r"[\w.]+\s*\{$)")
_ENDS_RE = re.compile(r"([;{}\[(]|->|=>)\s*$")
# A line ending in ) or ] is code only with a call or index shape (not "(see above)").
_CLOSE_END_RE = re.compile(r"[)\]]\s*$")
_INDEX_SHAPE_RE = re.compile(r"\w[(\[]")
_CLOSING_RE = re.compile(r"^[}\])]+[;,)]*$")
_ASSIGN_RE = re.compile(r"^[\w.\[\]]+(\s*:\s*[\w<>?,. \[\]]+)?\s*(=|\+=|-=|:=)\s*\S")
_CALL_RE = re.compile(r"^[\w.?!]+\(.*\)[;?!]*$")
_OPERATOR_RE = re.compile(r"(==|!=|&&|\|\||->|=>|::|\?\.|\+\+|<=|>=)")
_PUNCT_RE = re.compile(r"[(){}\[\];=<>\"'.:,]")
_PROSE_RE = re.compile(r"^[^;{}=<>]*[A-Za-z\u00c0-\u024f]{2,}([ ,]+[A-Za-z\u00c0-\u024f'\u00bf\u00a1]{1,}){4,}[^;{}=]*$")

_HARD_END_RE = re.compile(r"([;{}\[]|->|=>)\s*$")
_CALL_SHAPE_RE = re.compile(r"\w\(")

STRONG, WEAK, PROSE, NEUTRAL, OTHER, BLANK = "strong", "weak", "prose", "neutral", "other", "blank"


@dataclass(frozen=True)
class Found:
    """Code found in a text: text[start:end] is what leaves the message
    (with its fences, when fenced) and `code` what goes in the snippet."""

    start: int
    end: int
    code: str
    fence_tag: str = ""


_STRING_RE = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'')


def _is_prose(text: str) -> bool:
    """A sentence: five or more words, mostly letters and spaces, no code
    operator, no call shape and no code line ending. String literals do
    not count (`return "Not allowed for this user."` is code)."""
    text = _STRING_RE.sub("", text).strip()
    if not _PROSE_RE.match(text) or _OPERATOR_RE.search(text) or _HARD_END_RE.search(text):
        return False
    if _CALL_SHAPE_RE.search(text):
        return False
    letters = sum(1 for char in text if char.isalpha() or char.isspace())
    return letters >= 0.85 * len(text)


def classify_line(line: str) -> str:
    """One of STRONG, WEAK, PROSE, NEUTRAL, OTHER, BLANK."""
    text = line.strip()
    if not text:
        return BLANK
    if _COMMENT_RE.match(text):
        return STRONG
    if _STACK_RE.match(text):
        return NEUTRAL
    if _KEYWORD_RE.match(text) or _CLOSING_RE.match(text):
        return STRONG
    if _is_prose(text):
        return PROSE
    if _ENDS_RE.search(text) or _ASSIGN_RE.match(text) or _CALL_RE.match(text):
        return STRONG
    if _CLOSE_END_RE.search(text) and _INDEX_SHAPE_RE.search(text):
        return STRONG
    if line[:1] in (" ", "\t") and (_PUNCT_RE.search(text) or _OPERATOR_RE.search(text)):
        return WEAK
    if _OPERATOR_RE.search(text):
        return WEAK
    return OTHER


def _fenced(text: str):
    for match in FENCE_RE.finditer(text):
        code = match.group(3)
        if code.strip():
            return Found(match.start(), match.end(), code, match.group(2).lower())
    return None


def _line_spans(text: str) -> list:
    """(start, end) of each line, end without the newline."""
    spans = []
    start = 0
    for line in text.split("\n"):
        spans.append((start, start + len(line)))
        start += len(line) + 1
    return spans


def _best_run(kinds: list):
    """(first, last) line indexes of the longest qualifying code run."""
    best = None
    index = 0
    while index < len(kinds):
        if kinds[index] not in (STRONG, WEAK):
            index += 1
            continue
        end = index
        cursor = index
        while cursor < len(kinds) and kinds[cursor] in (STRONG, WEAK, BLANK):
            if kinds[cursor] != BLANK:
                end = cursor
            cursor += 1
        run = kinds[index:end + 1]
        lines = sum(1 for kind in run if kind != BLANK)
        strong = run.count(STRONG)
        if lines >= MIN_LINES and strong >= MIN_STRONG and strong * 2 >= lines:
            if best is None or lines > best[2]:
                best = (index, end, lines)
        index = cursor
    return None if best is None else (best[0], best[1])


def _join_gaps(lines: list, kinds: list) -> list:
    """An indented line that is neither code nor blank, between code lines
    (blank lines aside), is inside a block: it counts as weak code, so one
    odd line does not cut the block in two."""
    joined = list(kinds)
    for index, kind in enumerate(kinds):
        if kind not in (PROSE, OTHER) or lines[index][:1] not in (" ", "\t"):
            continue
        before = next((k for k in reversed(kinds[:index]) if k != BLANK), None)
        after = next((k for k in kinds[index + 1:] if k != BLANK), None)
        if before in (STRONG, WEAK) and after in (STRONG, WEAK):
            joined[index] = WEAK
    return joined


def find_code(text: str):
    """The code in a text (Found), or None when it does not look like code."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")[:SCAN_LIMIT]
    fenced = _fenced(text)
    if fenced is not None:
        return fenced
    lines = text.split("\n")
    run = _best_run(_join_gaps(lines, [classify_line(line) for line in lines]))
    if run is None:
        return None
    spans = _line_spans(text)
    start, end = spans[run[0]][0], spans[run[1]][1]
    return Found(start, end, text[start:end])


def has_code(text: str) -> bool:
    """True when the message holds code (find_code finds some)."""
    return find_code(text) is not None


# ---------------------------------------------------------------------------
# Language guess
# ---------------------------------------------------------------------------

# Regex sources per language id; each hit adds its weight.
_SIGNALS = {
    "kotlin": ((r"(?m)^\s*(\w+\s+)*fun\s+[\w<.]", 3), (r"(?m)^\s*(val|var)\s+\w+(\s*:\s*\w|\s*=)", 2),
               (r"\b(data|sealed|companion)\s+(class|object)\b", 3), (r"(?m)^\s*object\s+\w+", 2),
               (r"\bwhen\s*(\(|\{)", 2), (r"\?\.let\b|\bit\.\w+", 2), (r"\bsuspend\s+fun\b", 3),
               (r"(?m)^\s*import\s+[\w.]+\s*$", 1), (r"\blistOf\(|\bmutableListOf\(|\bprintln\(", 2)),
    "swift": ((r"(?m)^\s*(\w+\s+)*func\s+\w+", 3), (r"(?m)^\s*(let|var)\s+\w+(\s*:\s*\w|\s*=)", 1),
              (r"\bguard\s+let\b|\bif\s+let\b", 3), (r"(?m)^\s*(struct|protocol|extension)\s+\w+", 2),
              (r"\bimport\s+(UIKit|SwiftUI|Foundation|Combine)\b", 4), (r"@(State|Published|objc|MainActor)\b", 3),
              (r"\)\s*->\s*\w", 1), (r"\bself\.\w+", 1), (r"\bprint\(", 1)),
    "java": ((r"\b(public|private|protected)\s+(static\s+)?(final\s+)?(class|void|int|String|boolean|[A-Z]\w*(<.*>)?)\s+\w+",
              3), (r"(?m);\s*$", 1), (r"\bSystem\.out\.|\bnew\s+[A-Z]\w*(<.*>)?\(", 2),
             (r"@Override\b", 3), (r"(?m)^\s*import\s+[\w.]+(\.\*)?;\s*$", 3),
             (r"(?m)^\s*package\s+[\w.]+;\s*$", 3), (r"\b(String|int|boolean|void)\s+\w+\s*[=;(]", 2)),
    "groovy": ((r"(?m)^\s*(plugins|dependencies|android|repositories|buildscript|allprojects)\s*\{", 4),
               (r"(?m)^\s*(implementation|api|testImplementation|classpath|kapt)\s*[('\"]", 3),
               (r"(?m)^\s*apply\s+plugin\s*:", 4), (r"(?m)^\s*def\s+\w+", 2), (r"\bprintln\s+['\"]", 2)),
    "xml": ((r"^\s*<\?xml", 6), (r"(?m)^\s*<[A-Za-z][\w.:-]*(\s|/?>|$)", 2), (r"</[\w.:-]+>", 2),
            (r"\b(android|app|tools):\w+=\"", 3), (r"xmlns(:\w+)?=\"", 3)),
}
_COMPILED = {lang: tuple((re.compile(src), weight) for src, weight in signals)
             for lang, signals in _SIGNALS.items()}
# The winner needs this score and this lead over the second one.
MIN_SCORE = 3
MIN_LEAD = 2


def language_scores(code: str) -> dict:
    """{language id: score} of the keyword signals (for tests and tuning)."""
    head = (code or "")[:SCAN_LIMIT]
    scores = {}
    for lang, signals in _COMPILED.items():
        scores[lang] = sum(weight for pattern, weight in signals if pattern.search(head))
    return scores


def guess_language(code: str, fence_tag: str = "", known_ids=None) -> str:
    """Language id to preselect, or "" when unsure. `fence_tag` is the
    ```tag of a fenced block (a tag of an unsupported language means
    "" too); `known_ids` limits the answer to the offered languages."""
    from .. import languages as _languages

    known = set(known_ids) if known_ids is not None else None
    if fence_tag:
        language = _languages.by_fence_tag(fence_tag)
        found = language.id if language is not None else ""
        return found if known is None or found in known else ""
    scores = language_scores(code)
    if known is not None:
        scores = {lang: score for lang, score in scores.items() if lang in known}
    ranked = sorted(scores.items(), key=lambda item: -item[1])
    if not ranked or ranked[0][1] < MIN_SCORE:
        return ""
    if len(ranked) > 1 and ranked[0][1] - ranked[1][1] < MIN_LEAD:
        return ""
    return ranked[0][0]


_DECLARED_RE = re.compile(
    r"(?m)^\s*(?:@\w+(?:\(.*\))?\s+)*(?:(?:public|private|protected|internal|open|abstract|final|"
    r"static|sealed|data|enum|annotation|inner|value)\s+)*"
    r"(?:class|interface|object|struct|protocol|enum)\s+([A-Za-z_]\w*)")
_FUNCTION_RE = re.compile(r"(?m)^\s*(?:\w+\s+)*(?:fun|func)\s+(?:<[^>]*>\s*)?(?:[\w.]+\.)?([A-Za-z_]\w*)")
DEFAULT_NAME = "Snippet"


# Stem when nothing is declared, per language (a Gradle script is a build file).
_DEFAULT_STEMS = {"groovy": "build"}


def suggest_name(code: str, taken=(), language_id: str = "") -> str:
    """File name stem for the snippet: the first declared type, else the
    first function, else the language's default stem or DEFAULT_NAME; a
    number is added while the stem is in `taken` (stems of the snippets
    already in the box)."""
    match = _DECLARED_RE.search(code or "") or _FUNCTION_RE.search(code or "")
    stem = match.group(1) if match else _DEFAULT_STEMS.get(language_id, DEFAULT_NAME)
    used = {str(name).lower() for name in taken}
    candidate, number = stem, 2
    while candidate.lower() in used:
        candidate = "%s%d" % (stem, number)
        number += 1
    return candidate


def remove_segment(text: str, segment: str, hint: int = -1) -> str:
    """The text without `segment` (the code that became a snippet): at
    `hint` when it is still there, else its first occurrence; the text
    unchanged when it is gone. Blank lines left around the hole collapse
    into one and the ends are trimmed of blank lines."""
    if not segment:
        return text
    if hint >= 0 and text[hint:hint + len(segment)] == segment:
        start = hint
    else:
        start = text.find(segment)
        if start < 0:
            return text
    before, after = text[:start], text[start + len(segment):]
    before = before.rstrip(" \t")
    after = after.lstrip(" \t")
    if before.endswith("\n") and after.startswith("\n"):
        before = before.rstrip("\n") + "\n"
        after = "\n" + after.lstrip("\n")
    joined = before + after
    return joined.strip("\n")
