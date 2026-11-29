"""View Binding plugin.

View Binding generates, for each layout, a class and a field per id:

- XML id -> field: tv_pet_name -> tvPetName (split on "_", the first
  piece stays as is and the others get an initial capital; NEW_tv_notice
  -> NEWTvNotice).
- layout -> class: activity_cart.xml -> ActivityCartBinding (each piece
  with an initial capital, plus "Binding").

The Kotlin side uses the SAME conversion applied to the XML alias, so the
AI sees something coherent and restorable:

    @+id/tv_name  -> @+id/res_id_3     binding.tvName -> binding.resId3
    activity_cart.xml -> res_layout_2.xml
    ActivityCartBinding -> ResLayout2Binding

In Kotlin a binding field is recognized if the immediate receiver ends in
"binding" (binding.x, _binding!!.x, itemBinding.x) or if the name is the
form of a known id (from the XML of the submission or the chat map). An
XxxBinding class is recognized by its shape. NEW forms (NEWTvNotice)
stay as they are.
"""

from __future__ import annotations

import re

from ...core.lexer import TOKEN_IDENT
from . import ViewAccess

SUFFIX = "Binding"
# Members of the Binding classes that are not views.
NOT_FIELDS = frozenset((
    "root", "lifecycleOwner", "executePendingBindings", "invalidateAll",
    "unbind", "hasPendingBindings",
))
FIELD_ALIAS_RE = re.compile(r"^res[A-Z][a-z]+\d+$")
CLASS_ALIAS_RE = re.compile(r"^Res[A-Z][a-z]+\d+Binding$")
# Field of a NEW_ id (NEW_tv_notice -> NEWTvNotice) or its layout class.
NEW_RE = re.compile(r"^NEW[A-Z0-9][A-Za-z0-9]*$")


def _capitalize(part: str) -> str:
    return part[:1].upper() + part[1:]


def field(resource_id: str) -> str:
    """View Binding field of an id: tv_name -> tvName."""
    parts = resource_id.split("_")
    if len(parts) == 1:
        return resource_id
    return parts[0] + "".join(_capitalize(part) for part in parts[1:])


def binding_class(layout: str) -> str:
    """View Binding class of a layout: activity_cart -> ActivityCartBinding."""
    return "".join(_capitalize(part) for part in layout.split("_")) + SUFFIX


def id_of_field(name: str):
    """snake_case id of a field (tvName -> tv_name), only if the forward
    conversion reproduces it exactly; otherwise None."""
    if not name[:1].islower():
        return None
    snake = re.sub(r"[A-Z]", lambda m: "_" + m.group(0).lower(), name)
    return snake if field(snake) == name else None


def layout_of_class(name: str):
    """Layout of a Binding class (ActivityCartBinding -> activity_cart),
    only if the forward conversion reproduces it."""
    base = name[: -len(SUFFIX)]
    if not base[:1].isupper():
        return None
    snake = re.sub(r"(?<!^)[A-Z]", lambda m: "_" + m.group(0), base).lower()
    return snake if binding_class(snake) == name else None


def _receivers(tokens, index: int) -> list:
    """Receivers of an access a.b?.c!!.x, from the immediate one backwards."""
    names = []
    position = index - 1
    while len(names) < 4 and position >= 1 and tokens[position].text == ".":
        position -= 1
        while position >= 0 and tokens[position].text in ("?", "!"):
            position -= 1
        if position < 0 or tokens[position].type != TOKEN_IDENT:
            break
        names.append(tokens[position].text)
        position -= 1
    return names


def _is_binding(name: str) -> bool:
    return name.lower().endswith("binding")


def _is_call(tokens, index: int) -> bool:
    following = index + 1
    return following < len(tokens) and tokens[following].text in ("(", "<")


def _declared(symbols: dict, name: str) -> bool:
    entry = symbols.get(name)
    return entry is not None and entry[0] >= 3


class ViewBinding(ViewAccess):
    name = "view_binding"
    # Includes the conventional variable name (binding): it is not
    # sensitive and tells the AI it is the View Binding object.
    framework_names = frozenset((
        "_binding", "bind", "binding", "buildFeatures", "inflate",
        "layoutInflater", "root", "ViewBinding", "viewBinding",
        "ViewDataBinding",
    ))

    def obfuscate_ident(self, tokens, index, ctx):
        name = tokens[index].text
        if not name or name.startswith("NEW") or "`" in name:
            return None
        if name.endswith(SUFFIX) and len(name) > len(SUFFIX):
            return self._class(name, ctx)
        if not name[:1].islower() or _is_call(tokens, index):
            return None
        return self._field(tokens, index, name, ctx)

    def _class(self, name, ctx):
        layout = ctx.index("layout", binding_class).get(name)
        if layout is None:
            if ctx.allowlist.keeps(name):
                return None
            layout = layout_of_class(name)
            if layout is None:
                return None
        return binding_class(ctx.resource("layout", layout))

    def _field(self, tokens, index, name, ctx):
        receivers = _receivers(tokens, index)
        known = ctx.index("id", field).get(name)
        if receivers and _is_binding(receivers[0]):
            if name in NOT_FIELDS:
                return None
            if known is None:
                if ctx.allowlist.keeps(name):
                    return None
                known = id_of_field(name)
                if known is None:
                    return None
            return field(ctx.resource("id", known))
        if known is None or known == name:
            return None
        if receivers and not any(_is_binding(r) for r in receivers):
            return None
        if not receivers and (ctx.allowlist.keeps(name) or _declared(ctx.symbols, name)):
            return None
        return field(ctx.resource("id", known))

    def restore_aliases(self, mapping) -> dict:
        table = {}
        for resource_id in mapping.resources.names("id"):
            alias = mapping.resource_alias("id", resource_id)
            table[field(alias)] = field(resource_id)
        for layout in mapping.resources.names("layout"):
            alias = mapping.resource_alias("layout", layout)
            table[binding_class(alias)] = binding_class(layout)
        return table

    def prose_alias(self, mapping, word):
        if word.endswith(SUFFIX):
            for layout in mapping.resources.names("layout"):
                if binding_class(layout) == word:
                    return binding_class(mapping.resource_alias("layout", layout))
            return None
        for resource_id in mapping.resources.names("id"):
            if "_" in resource_id and field(resource_id) == word:
                return field(mapping.resource_alias("id", resource_id))
        return None

    def is_alias(self, name) -> bool:
        return bool(FIELD_ALIAS_RE.match(name) or CLASS_ALIAS_RE.match(name))

    def is_new(self, name) -> bool:
        return NEW_RE.match(name) is not None


PLUGIN = ViewBinding()
