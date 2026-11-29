"""UI translations: one JSON file per language, shared by every front end.

Each ``<code>.json`` is ``{"name": "<native name>", "messages": {...}}``
with flat ``"namespace.key": "text"`` messages. English is the reference
and the fallback for any missing key. The loader here is pure (no I/O
besides reading the files) so the desktop app and the tests can
both use it.
"""

from .catalog import (  # noqa: F401
    DEFAULT_LANGUAGE,
    I18N_DIR,
    Catalog,
    available_languages,
    load_language,
)
