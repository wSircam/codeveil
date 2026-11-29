"""Kotlin symbol classification.

scan_symbols takes the lexer tokens and returns name -> (priority, kind)
for every IDENT, keeping the highest priority (tie: the first seen).
The kind only decides the alias prefix; a misclassification breaks
nothing, so the rules are simple heuristics.
"""

from __future__ import annotations

from codeveil.core.lexer import TOKEN_IDENT, TOKEN_PUNCT

# Priorities: the higher wins; on a tie the first seen stays.
PRIORITY_DECL = 4
PRIORITY_PROP = 3
PRIORITY_CALL = 2
PRIORITY_SHAPE = 1
PRIORITY_PKG = 0

# Symbol kinds (they only decide the alias prefix).
KIND_CLS = "Cls"
KIND_FN = "fn"
KIND_PROP = "prop"
KIND_CONST = "CONST"
KIND_PKG = "pkg"

DECLARATION_KEYWORDS = ("class", "interface", "object", "typealias")


def scan_symbols(tokens: list) -> dict:
    """Classify every IDENT: name -> (priority, kind).

    Works over significant tokens (ignores WS and COMMENT). Backticks are
    removed from the name for the key. Never raises.
    """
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


def merge_symbols(a: dict, b: dict) -> dict:
    """Merge two results keeping the highest priority (tie: a wins)."""
    merged = dict(a)
    for name, entry in b.items():
        previous = merged.get(name)
        if previous is None or entry[0] > previous[0]:
            merged[name] = entry
    return merged


def _strip_backticks(text: str) -> str:
    """Remove backticks from an IDENT; returns "" if no name is left."""
    if text.startswith("`") and text.endswith("`") and len(text) >= 2:
        return text[1:-1]
    return text


def _classify(significant: list, index: int, name: str):
    """Classify the IDENT at significant[index]."""
    if _is_package_or_import_segment(significant, index):
        return PRIORITY_PKG, KIND_PKG
    if _is_double_colon_class(significant, index):
        return PRIORITY_SHAPE, KIND_CLS
    if _is_declaration_name(significant, index):
        return PRIORITY_DECL, KIND_CLS
    if _is_function_declaration_name(significant, index):
        return PRIORITY_DECL, KIND_FN
    if _is_property_declaration_name(significant, index):
        return PRIORITY_PROP, KIND_PROP
    if _is_receiver_name(significant, index):
        return PRIORITY_CALL, KIND_CLS
    if _is_call_target(significant, index):
        if name[:1].isupper():
            return PRIORITY_CALL, KIND_CLS
        return PRIORITY_CALL, KIND_FN
    if _is_const_shape(name):
        return PRIORITY_SHAPE, KIND_CONST
    if name[:1].isupper():
        return PRIORITY_SHAPE, KIND_CLS
    return PRIORITY_SHAPE, KIND_PROP


def _is_package_or_import_segment(significant: list, index: int) -> bool:
    """True if the IDENT is a package/import segment (not the last of the import).

    The route must alternate IDENT and PUNCT . until it reaches the
    keyword. The last segment of an import does not count (it is treated
    as a normal IDENT): it is detected with the immediate token, not by
    searching the whole rest.
    """
    back = index - 1
    while back >= 0:
        token = significant[back]
        if token.type == TOKEN_PUNCT and token.text == ".":
            back -= 1
            continue
        if token.type != TOKEN_IDENT:
            break
        if token.text in ("package", "import"):
            if token.text == "package":
                return True
            # The last segment of the import is treated as a normal IDENT.
            after = significant[index + 1] if index + 1 < len(significant) else None
            return after is not None and after.type == TOKEN_PUNCT and after.text == "."
        # Intermediate segment: it must be preceded by the keyword or by .
        before = significant[back - 1] if back > 0 else None
        if before is not None and before.type == TOKEN_PUNCT and before.text == ".":
            back -= 1
            continue
        if (
            before is not None
            and before.type == TOKEN_IDENT
            and before.text in ("package", "import")
        ):
            back -= 1
            continue
        break
    return False


def _is_declaration_name(significant: list, index: int) -> bool:
    """IDENT after class/interface/object/typealias (the previous one is not :: or .)."""
    previous = significant[index - 1] if index > 0 else None
    if previous is None or previous.type != TOKEN_IDENT:
        return False
    if previous.text not in DECLARATION_KEYWORDS:
        return False
    before_previous = significant[index - 2] if index > 1 else None
    if (
        before_previous is not None
        and before_previous.type == TOKEN_PUNCT
        and before_previous.text in ("::", ".")
    ):
        return False
    return True


def _is_dotted_access(significant: list, index: int) -> bool:
    """True if the previous token is a dot (access X.y or import X.y)."""
    previous = significant[index - 1] if index > 0 else None
    return (
        previous is not None
        and previous.type == TOKEN_PUNCT
        and previous.text == "."
    )


def _is_double_colon_class(significant: list, index: int) -> bool:
    """True if the IDENT is the `class` of a reference X::class.

    The lexer emits :: as two one-character PUNCT, so the two previous
    tokens are checked.
    """
    if significant[index].text != "class":
        return False
    if index < 2:
        return False
    first, second = significant[index - 2], significant[index - 1]
    return (
        first.type == TOKEN_PUNCT
        and first.text == ":"
        and second.type == TOKEN_PUNCT
        and second.text == ":"
    )


def _is_function_declaration_name(significant: list, index: int) -> bool:
    """fun [generics] IDENT (. IDENT)* ( -> the last is fn, receivers Cls."""
    # Direct case: fun foo(
    previous = significant[index - 1] if index > 0 else None
    if (
        previous is not None
        and previous.type == TOKEN_IDENT
        and previous.text == "fun"
    ):
        after = significant[index + 1] if index + 1 < len(significant) else None
        if after is not None and after.type == TOKEN_PUNCT and after.text == "(":
            return True
        # fun <T> foo( : the name comes after a balanced >.
        if after is not None and after.type == TOKEN_PUNCT and after.text == "<":
            depth = 0
            for token in significant[index + 1 :]:
                if token.type == TOKEN_PUNCT:
                    if token.text == "<":
                        depth += 1
                    elif token.text == ">":
                        depth -= 1
                    elif token.text == "(" and depth == 0:
                        return False
                elif token.type == TOKEN_IDENT and depth == 0:
                    return True
        return False
    # Case with a receiver: fun Receiver.name( or fun <T> Receiver.name(
    if _is_dotted_access(significant, index):
        back = index - 2
        # Skip a Receiver.sub chain (for example fun A.B.name().
        while back >= 0:
            token = significant[back]
            if token.type == TOKEN_IDENT:
                back -= 1
                if (
                    back >= 0
                    and significant[back].type == TOKEN_PUNCT
                    and significant[back].text == "."
                ):
                    back -= 1
                    continue
                break
            break
        if (
            back >= 0
            and significant[back].type == TOKEN_IDENT
            and significant[back].text == "fun"
        ):
            after = significant[index + 1] if index + 1 < len(significant) else None
            if after is not None and after.type == TOKEN_PUNCT and after.text == "(":
                return True
    # Case with generics: fun <T> foo( -> the IDENT comes after >.
    if (
        previous is not None
        and previous.type == TOKEN_PUNCT
        and previous.text == ">"
    ):
        depth = 0
        back = index - 1
        while back >= 0:
            token = significant[back]
            if token.type == TOKEN_PUNCT:
                if token.text == ">":
                    depth += 1
                elif token.text == "<":
                    depth -= 1
            back -= 1
            if depth == 0:
                break
        if (
            back >= 0
            and significant[back].type == TOKEN_IDENT
            and significant[back].text == "fun"
        ):
            return True
    return False


def _is_receiver_name(significant: list, index: int) -> bool:
    """True if the IDENT is the receiver of an extension: fun Receiver.name(.

    The receiver is classified Cls with call priority (2).
    """
    # Search backwards for "fun" skipping balanced generics.
    back = index - 1
    if back < 0:
        return False
    if significant[back].type == TOKEN_PUNCT and significant[back].text == ">":
        depth = 0
        while back >= 0:
            token = significant[back]
            if token.type == TOKEN_PUNCT:
                if token.text == ">":
                    depth += 1
                elif token.text == "<":
                    depth -= 1
            back -= 1
            if depth == 0:
                break
    if back < 0 or significant[back].type != TOKEN_IDENT:
        return False
    if significant[back].text != "fun":
        return False
    # The receiver is the immediate IDENT before this one (or the chain X.Y).
    return True


def _is_property_declaration_name(significant: list, index: int) -> bool:
    """IDENT after val/var (with optional generics; in Type.name the last one).

    Destructuring val (a, b) is covered: every IDENT in the parentheses is prop.
    """
    previous = significant[index - 1] if index > 0 else None
    if previous is None:
        return False
    if previous.type == TOKEN_IDENT and previous.text in ("val", "var"):
        # const val X: the CONST shape wins.
        before = significant[index - 2] if index > 1 else None
        if (
            before is not None
            and before.type == TOKEN_IDENT
            and before.text == "const"
        ):
            return False
        return True
    # Destructuring val (a, b): the IDENT is inside a parenthesis that
    # opens right after val/var.
    if previous.type == TOKEN_PUNCT and previous.text in ("(", ","):
        return _inside_destructuring_parentheses(significant, index)
    return False


def _inside_destructuring_parentheses(significant: list, index: int) -> bool:
    """True if the IDENT is inside ( ... ) following val/var."""
    depth = 0
    for back in range(index - 1, -1, -1):
        token = significant[back]
        if token.type == TOKEN_PUNCT:
            if token.text == ")":
                depth += 1
            elif token.text == "(":
                if depth == 0:
                    before = significant[back - 1] if back > 0 else None
                    return (
                        before is not None
                        and before.type == TOKEN_IDENT
                        and before.text in ("val", "var")
                    )
                depth -= 1
        elif token.type == TOKEN_IDENT and token.text in ("val", "var"):
            return False
    return False


def _is_call_target(significant: list, index: int) -> bool:
    """True if the IDENT is followed by ( and is not a declaration."""
    after = significant[index + 1] if index + 1 < len(significant) else None
    if after is None or after.type != TOKEN_PUNCT or after.text != "(":
        return False
    return True


def _is_const_shape(name: str) -> bool:
    """True if the name has the CONST shape (all uppercase with digits and _)."""
    if not name or not name[0].isupper():
        return False
    return all(c.isupper() or c.isdigit() or c == "_" for c in name)
