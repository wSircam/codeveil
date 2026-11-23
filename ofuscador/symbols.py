"""Clasificacion de simbolos Kotlin (04, seccion C).

scan_symbols recibe los tokens del lexer y devuelve nombre -> (prioridad, kind)
para cada IDENT, conservando la mayor prioridad (empate: el primero visto).
El kind solo decide el prefijo del alias; un error de clasificacion no rompe
nada, asi que las reglas son heuristicas y simples.
"""

from __future__ import annotations

from ofuscador.lexer import TOKEN_IDENT, TOKEN_PUNCT

# Prioridades de 04 C: mayor gana; empate queda el primero visto.
PRIORITY_DECL = 4
PRIORITY_PROP = 3
PRIORITY_CALL = 2
PRIORITY_SHAPE = 1
PRIORITY_PKG = 0

# Kinds de simbolo (solo deciden el prefijo del alias).
KIND_CLS = "Cls"
KIND_FN = "fn"
KIND_PROP = "prop"
KIND_CONST = "CONST"
KIND_PKG = "pkg"

DECLARATION_KEYWORDS = ("class", "interface", "object", "typealias")


def scan_symbols(tokens: list) -> dict:
    """Clasifica cada IDENT: nombre -> (prioridad, kind).

    Trabaja sobre tokens significativos (ignora WS y COMMENT). Los backticks
    se quitan del nombre para la clave. Nunca lanza excepcion.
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
    """Une dos resultados conservando la mayor prioridad (empate: gana a)."""
    merged = dict(a)
    for name, entry in b.items():
        previous = merged.get(name)
        if previous is None or entry[0] > previous[0]:
            merged[name] = entry
    return merged


def _strip_backticks(text: str) -> str:
    """Quita backticks de un IDENT; devuelve "" si no queda nombre."""
    if text.startswith("`") and text.endswith("`") and len(text) >= 2:
        return text[1:-1]
    return text


def _classify(significant: list, index: int, name: str):
    """Clasifica el IDENT en significant[index] segun la tabla de 04 C."""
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
    """True si el IDENT es un segmento de package/import (no ultimo del import).

    La ruta debe alternar IDENT y PUNCT . hasta llegar al keyword. El
    ultimo segmento de un import no cuenta (se trata como IDENT normal):
    se detecta con el token inmediato, no buscando en todo el resto.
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
            # El ultimo segmento del import se trata como IDENT normal.
            after = significant[index + 1] if index + 1 < len(significant) else None
            return after is not None and after.type == TOKEN_PUNCT and after.text == "."
        # Segmento intermedio: debe estar precedido por el keyword o por .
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
    """IDENT despues de class/interface/object/typealias (previo no es :: ni .)."""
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
    """True si el IDENT anterior es un punto (acceso X.y o import X.y)."""
    previous = significant[index - 1] if index > 0 else None
    return (
        previous is not None
        and previous.type == TOKEN_PUNCT
        and previous.text == "."
    )


def _is_double_colon_class(significant: list, index: int) -> bool:
    """True si el IDENT es el `class` de una referencia X::class.

    El lexer emite :: como dos PUNCT de un caracter, asi que se ven los
    dos tokens anteriores.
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
    """fun [genericos] IDENT (. IDENT)* ( -> el ultimo es fn, receptores Cls."""
    # Caso directo: fun foo(
    previous = significant[index - 1] if index > 0 else None
    if (
        previous is not None
        and previous.type == TOKEN_IDENT
        and previous.text == "fun"
    ):
        after = significant[index + 1] if index + 1 < len(significant) else None
        if after is not None and after.type == TOKEN_PUNCT and after.text == "(":
            return True
        # fun <T> foo( : el nombre viene despues de > balanceado.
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
    # Caso con receptor: fun Receptor.nombre( o fun <T> Receptor.nombre(
    if _is_dotted_access(significant, index):
        back = index - 2
        # Salta una cadena Receptor.sub (por ejemplo fun A.B.nombre().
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
    # Caso con genericos: fun <T> foo( -> el IDENT viene tras >.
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
    """True si el IDENT es receptor de una extension: fun Receptor.nombre(.

    El receptor se clasifica Cls con prioridad de llamada (2).
    """
    # Busca hacia atras el "fun" saltando genericos balanceados.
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
    # El receptor es el IDENT inmediato anterior a este (o la cadena X.Y).
    return True


def _is_property_declaration_name(significant: list, index: int) -> bool:
    """IDENT despues de val/var (con genericos opcionales; en Tipo.nombre el ultimo).

    La destructuracion val (a, b) se cubre: cada IDENT del parentesis es prop.
    """
    previous = significant[index - 1] if index > 0 else None
    if previous is None:
        return False
    if previous.type == TOKEN_IDENT and previous.text in ("val", "var"):
        # const val X: la forma CONST gana (08 B item 4).
        before = significant[index - 2] if index > 1 else None
        if (
            before is not None
            and before.type == TOKEN_IDENT
            and before.text == "const"
        ):
            return False
        return True
    # Destructuracion val (a, b): el IDENT esta dentro de un parentesis
    # que abre justo despues de val/var.
    if previous.type == TOKEN_PUNCT and previous.text in ("(", ","):
        return _inside_destructuring_parentheses(significant, index)
    return False


def _inside_destructuring_parentheses(significant: list, index: int) -> bool:
    """True si el IDENT esta dentro de ( ... ) que sigue a val/var."""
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
    """True si el IDENT esta seguido de ( y no es una declaracion."""
    after = significant[index + 1] if index + 1 < len(significant) else None
    if after is None or after.type != TOKEN_PUNCT or after.text != "(":
        return False
    return True


def _is_const_shape(name: str) -> bool:
    """True si el nombre tiene forma CONST (todo mayusculas con digitos y _)."""
    if not name or not name[0].isupper():
        return False
    return all(c.isupper() or c.isdigit() or c == "_" for c in name)
