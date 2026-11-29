"""Code side of Android: R.<type>.<name> and the context shared by the
XML and the view access plugins.

R.<type>.<name> (R.id.tv_name, R.layout.activity_cart) uses the resource
alias res_<type>_<n>, the SAME one as the XML (@+id/tv_name, the file
activity_cart.xml), even if the XML is not part of the submission: the
chat map remembers it. It is common to Android and does not depend on how
the views are accessed. android.R.* and the R of an allowed library
(com.google.android.material.R) stay as they are.
"""

from __future__ import annotations

from ..core.lexer import TOKEN_IDENT, TOKEN_PUNCT
from . import data, resources, view_access


class Context:
    """What the Android rules need during a submission."""

    def __init__(self, mapping, allowlist, symbols, options, report, plugins, known):
        self.mapping = mapping
        self.allowlist = allowlist
        self.symbols = symbols
        self.options = options
        self.report = report
        self.plugins = plugins
        # XML resources of this submission (pre-scan): type -> [name].
        self.known = known
        self._indexes = {}

    def resource(self, res_type: str, name: str) -> str:
        """Alias of the resource (NEW_ names stay as they are)."""
        return self.mapping.ensure_resource(res_type, name)

    def names(self, res_type: str) -> list:
        """Known resources of a type: those in the map and in the submission."""
        seen = list(self.mapping.resources.names(res_type))
        for name in self.known.get(res_type, ()):
            key = resources.key(name)
            if key not in seen:
                seen.append(key)
        return seen

    def index(self, res_type: str, shape) -> dict:
        """shape(name) -> name of the known resources of a type.

        Recomputed only if the number of known resources changes.
        """
        names = self.names(res_type)
        cache_key = (res_type, shape)
        cached = self._indexes.get(cache_key)
        if cached is None or cached[0] != len(names):
            table = {}
            for name in names:
                table.setdefault(shape(name), name)
            cached = (len(names), table)
            self._indexes[cache_key] = cached
        return cached[1]


def is_android(submission_languages) -> bool:
    """True if some block of the submission is in an Android language."""
    return any(getattr(language, "android", False) for language in submission_languages)


def _kept_r_names(submission_languages, submission_tokens, allowlist) -> set:
    """Names of R.<type>.<name> that stay as they are (android.R.id.home,
    R.style.Theme_MaterialComponents, a library R) and forms derived from a
    NEW_ (NEWTvNotice): they are not obfuscated nor counted as a leak."""
    names = set()
    for language, tokens in zip(submission_languages, submission_tokens):
        if not language.android or language.obfuscate_block is not None:
            continue
        for index, token in enumerate(tokens):
            if token.type == TOKEN_IDENT and token.text.startswith("NEW"):
                if view_access.form(token.text) == "new":
                    names.add(token.text)
            if token.text != "R":
                continue
            form = r_form(tokens, index)
            if form is not None and r_stays(tokens, index, form, allowlist):
                names.add(form[1])
    return names


def extend_allowlist(allowlist, submission_languages, submission_tokens=()):
    """Allowlist of an Android submission: keeps `android`, the resource
    types (R.drawable), the standard file names (strings.xml), the R.*
    names that stay as they are and the framework names of the active
    plugins (findViewById, inflate...)."""
    if not is_android(submission_languages):
        return allowlist
    names = {"android"} | set(resources.TYPES) | set(resources.STANDARD_FILES)
    names |= _kept_r_names(submission_languages, submission_tokens, allowlist)
    allowlist = allowlist.with_extra("android", sorted(names))
    return allowlist.with_extra("view_access", sorted(view_access.framework_names()))


def create_context(mapping, allowlist, symbols, options, report, blocks, langs, tokens):
    """Context of the submission, or None if there are no Android blocks.

    Pre-scans the resources of the XML blocks so that the code recognizes
    them even if the XML comes later in the submission.
    """
    if not is_android(langs):
        return None
    known = {}
    for block, language, block_tokens in zip(blocks, langs, tokens):
        if language.resources is None:
            continue
        for res_type, name in language.resources(block_tokens, block.filename):
            names = known.setdefault(res_type, [])
            if name not in names:
                names.append(name)
    plugins = view_access.active()
    return Context(mapping, allowlist, symbols, options, report, plugins, known)


def _is(token, token_type: str, text: str = None) -> bool:
    return token.type == token_type and (text is None or token.text == text)


def _qualifier(tokens, index: int) -> str:
    """Dotted path before R (com.x.R -> "com.x"), or "" if there is none."""
    parts = []
    position = index - 1
    while position >= 1 and _is(tokens[position], TOKEN_PUNCT, "."):
        previous = tokens[position - 1]
        if previous.type != TOKEN_IDENT:
            break
        parts.insert(0, previous.text)
        position -= 2
    return ".".join(parts)


def r_form(tokens, index: int):
    """(type, name) if tokens[index:] is R.<type>.<name>; otherwise None."""
    if index + 4 >= len(tokens) or tokens[index].text != "R":
        return None
    dot1, res_type, dot2, name = tokens[index + 1:index + 5]
    if not (
        _is(dot1, TOKEN_PUNCT, ".") and _is(dot2, TOKEN_PUNCT, ".")
        and _is(res_type, TOKEN_IDENT) and _is(name, TOKEN_IDENT)
        and res_type.text in resources.TYPES
    ):
        return None
    return res_type.text, name.text


def r_stays(tokens, index: int, form, allowlist) -> bool:
    """True if R.<type>.<name> stays as it is: android.R, the R of an
    allowed library or a name that the XML also leaves."""
    qualifier = _qualifier(tokens, index)
    if qualifier == "android":
        return True
    if qualifier and allowlist.keeps_package(qualifier + ".R"):
        return True
    return not data.should_obfuscate(*form)


def r_rule(tokens, index: int, ctx):
    """(text, next) for R.<type>.<name> at tokens[index]; None if it is
    not that form."""
    form = r_form(tokens, index)
    if form is None:
        return None
    res_type, name = form
    if not r_stays(tokens, index, form, ctx.allowlist):
        name = ctx.resource(res_type, name)
    return "R.%s.%s" % (res_type, name), index + 5


class Kotlin:
    """obfuscate hook for the IDENTs of a Kotlin block with Android."""

    def __init__(self, ctx):
        self.ctx = ctx

    def ident(self, tokens, index: int):
        """(text, next) if an Android rule applies; otherwise None."""
        done = r_rule(tokens, index, self.ctx)
        if done is not None:
            return done
        for plugin in self.ctx.plugins:
            text = plugin.obfuscate_ident(tokens, index, self.ctx)
            if text is not None:
                return text, index + 1
        return None

    def ident_import(self, tokens, index: int):
        """Last segment of an import (ActivityCartBinding)."""
        done = self.ident(tokens, index)
        return None if done is None else done[0]


def restore_table(mapping, xml: bool = False) -> dict:
    """alias -> original of the resources and of the forms derived by the
    active plugins (empty if the map has no resources)."""
    if mapping.resources.is_empty():
        return {}
    table = mapping.resources.table(xml)
    for alias, original in view_access.restore_aliases(mapping).items():
        table.setdefault(alias, original)
    return table
