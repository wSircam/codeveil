"""Swift symbol classification.

Same output as symbols.scan_symbols: name -> (priority, kind). The kind
only decides the alias prefix; a misclassification breaks nothing, so
the rules are simple heuristics:

| Situation | kind | Priority |
|---|---|---|
| IDENT after class, struct, enum, protocol, typealias, actor, associatedtype | Cls | 4 |
| IDENT after extension (the type already exists elsewhere) | Cls | 2 |
| IDENT after func | fn | 4 |
| IDENT after let/var; in `static let`/`class let` with CONST shape | prop / CONST | 3 |
| IDENT after case (enum) or in its list `case a, b(Int)` | prop / CONST by shape | 3 |
| let destructuring (a, b) | prop | 3 |
| IDENT followed by ( : uppercase Cls, lowercase fn | Cls / fn | 2 |
| Shape (CONST, uppercase, other) | CONST / Cls / prop | 1 |
| Import segment | pkg | 0 |
"""

from __future__ import annotations

from ...core.lexer import TOKEN_IDENT, TOKEN_PUNCT
from ...core.symbols import (
    KIND_CLS,
    KIND_CONST,
    KIND_FN,
    KIND_PKG,
    KIND_PROP,
    PRIORITY_CALL,
    PRIORITY_DECL,
    PRIORITY_PKG,
    PRIORITY_PROP,
    PRIORITY_SHAPE,
    _is_const_shape,
    _strip_backticks,
)

TYPE_KEYWORDS = frozenset(
    ("class", "struct", "enum", "protocol", "typealias", "actor", "associatedtype")
)
BINDING_KEYWORDS = frozenset(("let", "var"))
STATIC_KEYWORDS = frozenset(("static", "class"))
IMPORT_KINDS = frozenset(
    ("struct", "class", "enum", "protocol", "typealias", "func", "let", "var")
)
# Words that follow class/func/let without being the declared name
# (class func, class var, ...): they are classified by shape.
NOT_A_NAME = frozenset(
    (
        "func", "var", "let", "init", "deinit", "subscript", "override",
        "final", "open", "public", "private", "fileprivate", "internal",
        "static", "class", "required", "convenience", "mutating",
        "nonmutating", "dynamic", "lazy", "weak", "unowned", "indirect",
    )
)


def scan_symbols(tokens: list) -> dict:
    """Classify every IDENT: name -> (priority, kind). Never raises."""
    try:
        significant = [t for t in tokens if t.type not in ("WS", "COMMENT")]
        symbols = {}
        for index, token in enumerate(significant):
            if token.type != TOKEN_IDENT:
                continue
            name = _strip_backticks(token.text)
            if not name:
                continue
            priority, kind = _classify(significant, index, name)
            previous = symbols.get(name)
            if previous is None or priority > previous[0]:
                symbols[name] = (priority, kind)
        return symbols
    except Exception:
        return {}


def _text(significant: list, index: int, kind: str):
    """Text of the token at index if it has the given type, or None."""
    if 0 <= index < len(significant) and significant[index].type == kind:
        return significant[index].text
    return None


def _shape(name: str):
    """Classification by shape (priority 1)."""
    if _is_const_shape(name):
        return PRIORITY_SHAPE, KIND_CONST
    if name[:1].isupper():
        return PRIORITY_SHAPE, KIND_CLS
    return PRIORITY_SHAPE, KIND_PROP


def _classify(significant: list, index: int, name: str):
    """Classify the IDENT at significant[index] using the module table."""
    if _is_import_segment(significant, index):
        return PRIORITY_PKG, KIND_PKG
    previous = _text(significant, index - 1, TOKEN_IDENT)
    if name in NOT_A_NAME:
        return _shape(name)
    if previous in TYPE_KEYWORDS and _text(significant, index - 2, TOKEN_PUNCT) != ".":
        return PRIORITY_DECL, KIND_CLS
    if previous == "extension":
        return PRIORITY_CALL, KIND_CLS
    if previous == "func":
        return PRIORITY_DECL, KIND_FN
    if previous in BINDING_KEYWORDS:
        static = _text(significant, index - 2, TOKEN_IDENT) in STATIC_KEYWORDS
        if static and _is_const_shape(name):
            return PRIORITY_PROP, KIND_CONST
        return PRIORITY_PROP, KIND_PROP
    if previous == "case" or _in_case_list(significant, index):
        if _is_const_shape(name):
            return PRIORITY_PROP, KIND_CONST
        return PRIORITY_PROP, KIND_PROP
    if _in_destructuring(significant, index):
        return PRIORITY_PROP, KIND_PROP
    if _text(significant, index + 1, TOKEN_PUNCT) == "(":
        if name[:1].isupper():
            return PRIORITY_CALL, KIND_CLS
        return PRIORITY_CALL, KIND_FN
    return _shape(name)


def _is_import_segment(significant: list, index: int) -> bool:
    """True if the IDENT is a segment of an import path.

    The path alternates IDENT and PUNCT . until it reaches import (with
    an optional kind in between: import struct Module.Type). With a
    kind, the last segment is the imported symbol and is classified
    normally.
    """
    last = _text(significant, index + 1, TOKEN_PUNCT) != "."
    back = index - 1
    while back >= 0:
        previous = _text(significant, back, TOKEN_IDENT)
        if previous == "import":
            return True
        if previous in IMPORT_KINDS:
            if _text(significant, back - 1, TOKEN_IDENT) != "import":
                return False
            return not last
        if _text(significant, back, TOKEN_PUNCT) != ".":
            return False
        if _text(significant, back - 1, TOKEN_IDENT) is None:
            return False
        back -= 2
    return False


def _in_case_list(significant: list, index: int) -> bool:
    """True if the IDENT follows a comma of a case list a, b(Int), c."""
    back = index - 1
    while back >= 0:
        if _text(significant, back, TOKEN_PUNCT) != ",":
            return False
        back -= 1
        if _text(significant, back, TOKEN_PUNCT) == ")":
            back = _skip_parentheses_back(significant, back)
        if _text(significant, back, TOKEN_IDENT) is None:
            return False
        if _text(significant, back - 1, TOKEN_IDENT) == "case":
            return True
        back -= 1
    return False


def _skip_parentheses_back(significant: list, close: int) -> int:
    """From a ) return the index of the token before its matching (."""
    depth = 0
    back = close
    while back >= 0:
        text = _text(significant, back, TOKEN_PUNCT)
        if text == ")":
            depth += 1
        elif text == "(":
            depth -= 1
            if depth == 0:
                return back - 1
        back -= 1
    return -1


def _in_destructuring(significant: list, index: int) -> bool:
    """True if the IDENT is inside ( ... ) following let/var."""
    if _text(significant, index - 1, TOKEN_PUNCT) not in ("(", ","):
        return False
    depth = 0
    for back in range(index - 1, -1, -1):
        token = significant[back]
        if token.type == TOKEN_PUNCT and token.text == ")":
            depth += 1
        elif token.type == TOKEN_PUNCT and token.text == "(":
            if depth == 0:
                return _text(significant, back - 1, TOKEN_IDENT) in BINDING_KEYWORDS
            depth -= 1
        elif token.type == TOKEN_IDENT and token.text in BINDING_KEYWORDS:
            return False
    return False
