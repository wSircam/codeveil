"""Path statements: package and import, per language.

Moved out of obfuscate.py. The keywords that open a statement
(package/import in Kotlin, import in Swift), the first segment that is
kept and whether an import is kept because of the allowlist come from
the language definition (codeveil/languages).
"""

from __future__ import annotations

from .lexer import TOKEN_COMMENT, TOKEN_IDENT, TOKEN_PUNCT, TOKEN_WS
from .textproc import _shape_kind

ROUTE_WORDS = ("package", "import", "as")


def kind_of(symbols: dict, name: str) -> str:
    """Kind of a name according to the pre-scan, or by shape."""
    entry = symbols.get(name)
    if entry is not None:
        return entry[1]
    return _shape_kind(name)


def at_statement_start(tokens: list, index: int) -> bool:
    """True if the token is the first one on its line."""
    if index == 0:
        return True
    previous = tokens[index - 1]
    return previous.type == TOKEN_WS and "\n" in previous.text


def statement_end(tokens: list, start: int) -> int:
    """Exclusive index of the end of the statement: end of line or ;."""
    index = start + 1
    total = len(tokens)
    while index < total:
        token = tokens[index]
        if token.type == TOKEN_PUNCT and token.text == ";":
            return index + 1
        if "\n" in token.text:
            return index
        index += 1
    return total


def is_statement(tokens: list, index: int, language) -> bool:
    """True if tokens[index] opens a path statement of the language."""
    token = tokens[index]
    return (
        token.type == TOKEN_IDENT
        and token.text in language.path_statements
        and at_statement_start(tokens, index)
    )


def _kind_index(tokens, start, end, language):
    """Index of the kind of a Swift import (import struct X.Y), or None."""
    if not language.import_kinds:
        return None
    for index in range(start + 1, end):
        token = tokens[index]
        if token.type == TOKEN_WS:
            continue
        if token.type == TOKEN_IDENT and token.text in language.import_kinds:
            return index
        return None
    return None


def _ident(name, mapping, allowlist, symbols) -> str:
    """Normal IDENT inside the statement: allowlist or alias."""
    if allowlist.keeps(name):
        return name
    return mapping.ensure_symbol(name, kind_of(symbols, name))


def route_parts(tokens, start, end, language):
    """Parts of a package or import statement.

    Returns (kind_index, as_index, route_end, segment_indexes, dotted):
    the index of the Swift kind (or None), that of `as` (or None), the
    exclusive end of the route, the indexes of its segments and the
    dotted route.
    """
    kind_index = _kind_index(tokens, start, end, language)
    as_index = None
    for index in range(start + 1, end):
        token = tokens[index]
        if token.type == TOKEN_IDENT and token.text == "as":
            as_index = index
            break
    route_end = as_index if as_index is not None else end
    segment_indexes = [
        index
        for index in range(start + 1, route_end)
        if tokens[index].type == TOKEN_IDENT and index != kind_index
    ]
    dotted = ".".join(tokens[index].text for index in segment_indexes)
    return kind_index, as_index, route_end, segment_indexes, dotted


def keeps_verbatim(dotted, segment_indexes, tokens, allowlist, language) -> bool:
    """True if the statement is kept whole because of the allowlist
    (package prefix or, in Swift, an allowed module)."""
    if allowlist.keeps_package(dotted):
        return True
    return bool(
        language.import_by_allowlist
        and segment_indexes
        and allowlist.keeps(tokens[segment_indexes[0]].text)
    )


def render_pkg_import(tokens, start, end, mapping, allowlist, symbols, language,
                      ident_hook=None) -> str:
    """Render a package or import statement.

    ident_hook(tokens, index) (optional, Android) may give the text of the
    last segment of an import (ActivityCartBinding) or None.
    """
    is_import = tokens[start].text == "import"
    kind_index, as_index, route_end, segment_indexes, dotted = route_parts(
        tokens, start, end, language
    )
    verbatim = "".join(token.text for token in tokens[start:end])
    if keeps_verbatim(dotted, segment_indexes, tokens, allowlist, language):
        if as_index is None:
            return verbatim
        # import android.provider.Settings as AndroidSettings: the route is
        # public, the local name is the user's and gets the same alias as
        # in the body.
        kept = [token.text for token in tokens[start:route_end]]
        for token in tokens[route_end:end]:
            if token.type == TOKEN_IDENT and token.text not in ROUTE_WORDS:
                kept.append(_ident(token.text, mapping, allowlist, symbols))
            else:
                kept.append(token.text)
        return "".join(kept)
    # Only in an import is the last segment treated as a normal IDENT
    # (so that it matches the class alias, and R stays R in
    # "import com.example.ui.R as UiR"), unless the route ends in ".*"
    # or in a dangling dot.
    last_index = None
    if segment_indexes and is_import:
        last_candidate = segment_indexes[-1]
        trailing = [
            token
            for token in tokens[last_candidate + 1 : route_end]
            if token.type != TOKEN_WS
        ]
        if not trailing:
            last_index = last_candidate
    out = []
    for index in range(start, end):
        token = tokens[index]
        is_segment = (
            index < route_end
            and token.type == TOKEN_IDENT
            and token.text not in ROUTE_WORDS
            and index != kind_index
        )
        if not is_segment:
            if token.type == TOKEN_IDENT and index >= route_end:
                # Local alias of an import: normal IDENT.
                out.append(_ident(token.text, mapping, allowlist, symbols))
            else:
                out.append(token.text)
            continue
        name = token.text
        if segment_indexes and index == segment_indexes[0]:
            if name in language.first_segments:
                out.append(name)
            else:
                out.append(mapping.ensure_symbol(name, "pkg"))
        elif last_index is not None and index == last_index:
            hooked = ident_hook(tokens, index) if ident_hook is not None else None
            out.append(hooked if hooked is not None else _ident(name, mapping, allowlist, symbols))
        else:
            out.append(mapping.ensure_symbol(name, "pkg"))
    return "".join(out)


def route_segments(tokens, language) -> set:
    """Names used as segments in the package and import lines of a block."""
    names = set()
    if not language.first_segments:
        return names
    for index in range(len(tokens)):
        if is_statement(tokens, index, language):
            end = statement_end(tokens, index)
            _kind, _as, _route_end, segments, _dotted = route_parts(tokens, index, end, language)
            names.update(tokens[segment].text for segment in segments)
    return names


def _significant(tokens, index: int, step: int) -> int:
    index += step
    while 0 <= index < len(tokens) and tokens[index].type in (TOKEN_WS, TOKEN_COMMENT):
        index += step
    return index


def kept_route(tokens, index, route_names, allowlist, language) -> list:
    """Token indexes of a full route written in the code that stay as is,
    or [] when tokens[index] does not open one.

    - A platform route (android.widget.Toast, com.squareup.moshi.Moshi):
      its lowercase segments form an allowed package prefix, so they stay
      together with the class right after them; what follows the class
      goes through the normal rules.
    - A project route (new Intent(this, org.example.Main.class)): only the
      first segment (com, org, ...) stays, like in the package and import
      lines, when the next segment is also a segment of those lines.
    """
    if not language.first_segments:
        return []
    before = _significant(tokens, index, -1)
    if before >= 0 and tokens[before].text == ".":
        return []
    chain = [index]
    position = index
    while True:
        dot = _significant(tokens, position, 1)
        if dot >= len(tokens) or tokens[dot].text != ".":
            break
        nxt = _significant(tokens, dot, 1)
        if nxt >= len(tokens) or tokens[nxt].type != TOKEN_IDENT:
            break
        chain.append(nxt)
        position = nxt
    if len(chain) < 2:
        return []
    names = [tokens[i].text for i in chain]
    lower = 0
    while lower < len(names) and names[lower][:1].islower():
        lower += 1
    if 0 < lower < len(names) and allowlist.keeps_package(".".join(names[:lower])):
        return chain[: lower + 1]
    if names[0] in language.first_segments and names[1] in route_names:
        return chain[:1]
    return []


def kept_route_positions(tokens, allowlist, language) -> set:
    """Indexes of the tokens of a block that stay as is because they are
    part of a full route in the code (see kept_route).

    A class of a platform route that the block also uses on its own as a
    project name (its own Moshi annotation next to com.squareup.moshi.Moshi)
    is left out: it gets its alias, so the project name never shows.
    """
    route_names = route_segments(tokens, language)
    if not route_names and not language.first_segments:
        return set()
    positions = set()
    index = 0
    total = len(tokens)
    while index < total:
        if is_statement(tokens, index, language):
            index = statement_end(tokens, index)
            continue
        if tokens[index].type == TOKEN_IDENT and index not in positions:
            positions.update(kept_route(tokens, index, route_names, allowlist, language))
        index += 1
    if not positions:
        return positions
    own = {token.text for index, token in enumerate(tokens)
           if token.type == TOKEN_IDENT and index not in positions
           and not allowlist.keeps(token.text)}
    return {index for index in positions
            if not (tokens[index].text[:1].isupper() and tokens[index].text in own)}


def imported_kept_names(all_tokens, langs, allowlist) -> list:
    """Names imported by an import that is kept whole (allowlist package
    prefix, e.g. java.util.concurrent.atomic.AtomicBoolean).

    The import is left as is, so the name must also stay as is in the
    body (without this the import said AtomicBoolean and the usage Cls3).
    Only the last segment of a simple `import` (without `as` or `.*`).
    """
    names = []
    for tokens, language in zip(all_tokens, langs):
        for index in range(len(tokens)):
            if tokens[index].text != "import" or not is_statement(tokens, index, language):
                continue
            end = statement_end(tokens, index)
            _kind, as_index, route_end, segments, dotted = route_parts(
                tokens, index, end, language
            )
            if as_index is not None or not segments:
                continue
            rest = tokens[segments[-1] + 1 : route_end]
            if any(t.type != TOKEN_WS and t.text != ";" for t in rest):
                continue
            if not allowlist.keeps_package(dotted):
                continue
            name = tokens[segments[-1]].text
            if name not in names:
                names.append(name)
    return names


def import_routes(tokens, language) -> list:
    """Dotted routes of the import statements of a block, in order
    ("retrofit2.http.GET", "retrofit2.http" for "import retrofit2.http.*").
    Used to detect the library packs a chat uses."""
    routes = []
    if "import" not in language.path_statements:
        return routes
    for index in range(len(tokens)):
        if tokens[index].text != "import" or not is_statement(tokens, index, language):
            continue
        end = statement_end(tokens, index)
        dotted = route_parts(tokens, index, end, language)[4]
        if dotted and dotted not in routes:
            routes.append(dotted)
    return routes
