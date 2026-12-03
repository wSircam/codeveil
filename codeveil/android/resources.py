"""Android resources: types, alias shape and names.

A project resource (R.id.tv_name, @string/greeting, the file
activity_cart.xml) is identified by (type, name). Its alias is
`res_<type>_<n>` with one counter per type: res_id_1, res_string_1,
res_layout_1. The type is the Android resource type name (it says
nothing about the project) and the number suggests no meaning. The alias
is a valid resource name (lowercase, digits and underscore), so it works
the same in the XML and in R.<type>.<alias>.

Only styles may contain dots (Theme.Shop); in R they are written with an
underscore (R.style.Theme_Shop). The key of a resource is its R form
(dots -> underscore); the map remembers the dotted form to restore the
XML.

Module with no dependencies on the rest of the package (mapping.py uses
it).
"""

from __future__ import annotations

import re

# Android resource types (R.<type>).
TYPES = frozenset((
    "anim", "animator", "array", "attr", "bool", "color", "dimen",
    "drawable", "font", "fraction", "id", "integer", "interpolator",
    "layout", "menu", "mipmap", "navigation", "plurals", "raw", "string",
    "style", "styleable", "transition", "xml",
))
# Order used to pick an alias when the same name exists under several
# types and is looked up without a type (prompt prose).
PRIORITY = (
    "id", "layout", "string", "drawable", "color", "dimen", "style",
    "menu", "navigation", "attr", "array", "plurals", "integer", "bool",
    "mipmap", "font", "raw", "xml", "anim", "animator", "interpolator",
    "transition", "fraction", "styleable",
)

# Standard file names (values files and the manifest): they are not
# resources and stay as they are.
STANDARD_FILES = frozenset((
    "AndroidManifest", "arrays", "attrs", "bools", "colors", "dimens", "ids",
    "integers", "plurals", "strings", "styles", "themes", "values",
))

ALIAS_RE = re.compile(r"^res_([a-z]+)_(\d+)$")
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*$")
NEW_PREFIX = "NEW_"


def alias(res_type: str, number: int) -> str:
    """Resource alias: res_<type>_<n>."""
    return "res_%s_%d" % (res_type, number)


def parse(text: str):
    """(type, number) if text has the shape of a resource alias; else None."""
    found = ALIAS_RE.match(text or "")
    if found is None or found.group(1) not in TYPES:
        return None
    return found.group(1), int(found.group(2))


def in_mapping(mapping) -> bool:
    """True if the chat mapping holds resource aliases (res_<type>_<n>),
    i.e. the obfuscation produced them; False for None. Header condition
    of the Android resources line for code languages."""
    return mapping is not None and not mapping.resources.is_empty()


def key(name: str) -> str:
    """R form of a resource name (dots -> underscore)."""
    return name.replace(".", "_")


def is_name(name: str) -> bool:
    """True if name can be a resource name (with dots: styles)."""
    return NAME_RE.match(name or "") is not None


def is_new(name: str) -> bool:
    """The NEW_ names given by the AI are never obfuscated."""
    return (name or "").startswith(NEW_PREFIX)


def style_segments(name: str) -> list:
    """Segments of a style name (separated by dot or underscore)."""
    return [part for part in re.split(r"[._]", name or "") if part]


def is_library_style(name: str, words) -> bool:
    """True if every segment of the style is a library word
    (Theme.MaterialComponents.DayNight): that style is not obfuscated.

    The same rule holds with dots (XML) and with underscores (R.style),
    so both sides decide the same way.
    """
    parts = style_segments(name)
    return bool(parts) and all(part in words for part in parts)
