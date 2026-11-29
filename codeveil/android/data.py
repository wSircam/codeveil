"""Lists from data/base/xml for the Android rules.

- attributes.txt: local names of known attributes (android:, app:,
  tools: and without namespace). An app: attribute not listed here is
  obfuscated.
- values.txt: technical values (match_parent, gone, textPassword...).
- styles.txt: library style and theme segments.

The three lists are also loaded into the allowlist when the submission
carries an XML block (see languages/xml.py); here they are read once to
decide what is technical inside the XML.
"""

from __future__ import annotations

import os

from ..core.allowlist import _read_names
from . import resources

_FOLDER = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "base", "xml"
)
_CACHE = {}


def _names(filename: str) -> frozenset:
    names = _CACHE.get(filename)
    if names is None:
        names = frozenset(_read_names(os.path.join(_FOLDER, filename)))
        _CACHE[filename] = names
    return names


def attributes() -> frozenset:
    return _names("attributes.txt")


def values() -> frozenset:
    return _names("values.txt")


def styles() -> frozenset:
    return _names("styles.txt")


def should_obfuscate(res_type: str, name: str) -> bool:
    """Decision shared by the XML and R.<type>.<name>: a resource is
    obfuscated unless it is NEW_, a library style or a known attr."""
    if resources.is_new(name):
        return False
    if res_type == "style" and resources.is_library_style(name, styles()):
        return False
    if res_type == "attr" and name in attributes():
        return False
    return True
