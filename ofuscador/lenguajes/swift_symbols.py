"""Clasificacion de simbolos Swift (04 C adaptada, etapa 9).

Misma salida que symbols.scan_symbols: nombre -> (prioridad, kind). El
kind solo decide el prefijo del alias; un error de clasificacion no
rompe nada, asi que las reglas son heuristicas y simples:

| Situacion | kind | Prioridad |
|---|---|---|
| IDENT despues de class, struct, enum, protocol, typealias, actor, associatedtype | Cls | 4 |
| IDENT despues de extension (el tipo ya existe en otro lado) | Cls | 2 |
| IDENT despues de func | fn | 4 |
| IDENT despues de let/var; en `static let`/`class let` con forma CONST | prop / CONST | 3 |
| IDENT despues de case (enum) o en su lista `case a, b(Int)` | prop / CONST por forma | 3 |
| Destructuracion let (a, b) | prop | 3 |
| IDENT seguido de ( : mayuscula Cls, minuscula fn | Cls / fn | 2 |
| Forma (CONST, mayuscula, otro) | CONST / Cls / prop | 1 |
| Segmento de import | pkg | 0 |
"""

from __future__ import annotations

from ..lexer import TOKEN_IDENT, TOKEN_PUNCT
from ..symbols import (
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
# Palabras que siguen a class/func/let sin ser el nombre declarado
# (class func, class var, ...): se clasifican por forma.
NOT_A_NAME = frozenset(
    (
        "func", "var", "let", "init", "deinit", "subscript", "override",
        "final", "open", "public", "private", "fileprivate", "internal",
        "static", "class", "required", "convenience", "mutating",
        "nonmutating", "dynamic", "lazy", "weak", "unowned", "indirect",
    )
)


def scan_symbols(tokens: list) -> dict:
    """Clasifica cada IDENT: nombre -> (prioridad, kind). Nunca lanza."""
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
    """Texto del token en index si es del tipo dado, o None."""
    if 0 <= index < len(significant) and significant[index].type == kind:
        return significant[index].text
    return None


def _shape(name: str):
    """Clasificacion por forma (prioridad 1)."""
    if _is_const_shape(name):
        return PRIORITY_SHAPE, KIND_CONST
    if name[:1].isupper():
        return PRIORITY_SHAPE, KIND_CLS
    return PRIORITY_SHAPE, KIND_PROP


def _classify(significant: list, index: int, name: str):
    """Clasifica el IDENT en significant[index] segun la tabla del modulo."""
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
    """True si el IDENT es un segmento de la ruta de un import.

    La ruta alterna IDENT y PUNCT . hasta llegar a import (con un tipo
    opcional en medio: import struct Modulo.Tipo). Con tipo, el ultimo
    segmento es el simbolo importado y se clasifica normal.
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
    """True si el IDENT sigue a una coma de una lista case a, b(Int), c."""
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
    """Desde un ) devuelve el indice del token anterior a su ( pareja."""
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
    """True si el IDENT esta dentro de ( ... ) que sigue a let/var."""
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
