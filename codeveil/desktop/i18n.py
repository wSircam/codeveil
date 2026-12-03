"""UI strings for the desktop app, read through codeveil.i18n.

The source of truth is codeveil/i18n/<lang>.json, loaded by
codeveil.i18n.load_language (language with English fallback, plural forms
and {placeholder} substitution). Translator exposes that catalog to QML as
the context property i18n, with a language property that notifies on change
so QML bindings re-evaluate.
"""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal, Slot

from .. import i18n as catalogs
from ..ui_logic.errors import error_display

DEFAULT_LANGUAGE = catalogs.DEFAULT_LANGUAGE


def available_languages() -> list:
    """Codes of the translation files, English first."""
    return [item["code"] for item in catalogs.available_languages()]


class Translator(QObject):
    """QML-facing translator: i18n.tr(key, params) and i18n.language."""

    languageChanged = Signal()

    def __init__(self, language: str = DEFAULT_LANGUAGE, parent=None):
        super().__init__(parent)
        self._catalog = catalogs.load_language(language)

    @property
    def catalog(self) -> catalogs.Catalog:
        return self._catalog

    @Property(str, notify=languageChanged)
    def language(self) -> str:
        return self._catalog.code

    @Property("QStringList", constant=True)
    def languages(self) -> list:
        return available_languages()

    @Slot(str)
    def setLanguage(self, language: str) -> None:
        before = self._catalog.code
        self._catalog = catalogs.load_language(language)
        if self._catalog.code != before:
            self.languageChanged.emit()

    @Slot(str, result=str)
    @Slot(str, "QVariantMap", result=str)
    def tr(self, key: str, params=None) -> str:
        return self._catalog.t(key, dict(params) if params else None)

    @Slot("QVariant", result="QVariant")
    def errorDisplay(self, error):
        """Display message ({"key", "params", "verbatim"?}) of a service
        error object, for Msg.tr in QML (ErrorText); a display message is
        returned as is, nothing gives null."""
        error = _plain(error)
        if isinstance(error, dict) and ("key" in error or "verbatim" in error):
            return error
        return error_display(error)


def _plain(value):
    """QML hands over QVariantMap/list objects; plain dict and list copies."""
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value
