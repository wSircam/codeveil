"""Startup diagnostics, the first-run state and the remembered window state."""

from __future__ import annotations

import os

from PySide6.QtCore import Property, QObject, QRect, Signal, Slot
from PySide6.QtGui import QGuiApplication, QWindow

from ... import VERSION
from ...configuration.home_perms import loose_permissions
from ...configuration.logs import log_event
from ...ui_logic.settings import SETTINGS_SECTIONS
from ...ui_logic.startup import (
    GUIDE_STEPS, home_notice, startup_diagnosis, startup_settings_target)

ORGANIZATION = "codeveil"


def settings_tab_index(target: dict) -> int:
    """Index of the Settings tab for a startup_settings_target section."""
    section = target.get("section")
    return SETTINGS_SECTIONS.index(section) if section in SETTINGS_SECTIONS else -1


def diagnosis_dict(config, chosen=None) -> dict:
    """The startup diagnosis as a plain dict for QML. title, detail and button
    are {key, params} messages (translate with I18n.tr), or None when ready."""
    diagnosis = startup_diagnosis(config, chosen)
    target = startup_settings_target(diagnosis)

    def as_dict(message):
        return message.as_dict() if message is not None else None

    return {
        "ready": diagnosis.ready,
        "kind": diagnosis.kind,
        "provider": diagnosis.provider,
        "title": as_dict(diagnosis.title),
        "detail": as_dict(diagnosis.detail),
        "button": as_dict(diagnosis.button),
        "target": target,
        "settingsTab": settings_tab_index(target),
    }


class StartupBridge(QObject):
    """Exposed to QML as ``startup``.

    needsSetup: a provider, a model or an API key is missing.
    diagnosis: dict from diagnosis_dict. guideSteps: i18n keys of the how-to.
    showGuide: ready and the open chat is a draft (the guide is for an empty draft).
    homeNotice: {key, params} warning when other accounts can read
    CODEVEIL_HOME (checked once at startup), or None.
    """

    needsSetupChanged = Signal()
    diagnosisChanged = Signal()
    showGuideChanged = Signal()
    draftBlockedChanged = Signal()

    def __init__(self, ctx=None, parent=None):
        super().__init__(parent)
        # BridgeContext: service, tasks, app_state, events (None in shell tests).
        self.ctx = ctx
        self._diagnosis = diagnosis_dict(None)
        self._chosen = None
        self._generation = 0
        self._home_notice = None
        home = getattr(ctx.service, "home", None) if ctx is not None else None
        if isinstance(home, (str, os.PathLike)):
            notice = home_notice(loose_permissions(home), home)
            if notice is not None:
                log_event("warning: CODEVEIL_HOME can be read by other accounts")
                self._home_notice = notice.as_dict()
        if ctx is not None:
            ctx.events.settingsChanged.connect(self.refresh)
            ctx.app_state.openChatIdChanged.connect(self.showGuideChanged)
            ctx.app_state.openChatIdChanged.connect(self.draftBlockedChanged)
            self.refresh()

    @Property(bool, notify=needsSetupChanged)
    def needsSetup(self) -> bool:
        return not self._diagnosis["ready"]

    @Property("QVariantMap", notify=diagnosisChanged)
    def diagnosis(self) -> dict:
        return self._diagnosis

    @Property(str, constant=True)
    def version(self) -> str:
        return VERSION

    @Property("QVariant", constant=True)
    def homeNotice(self):
        return self._home_notice

    @Property("QStringList", constant=True)
    def guideSteps(self) -> list:
        return list(GUIDE_STEPS)

    @Property(bool, notify=showGuideChanged)
    def showGuide(self) -> bool:
        draft = self.ctx is None or not self.ctx.app_state.openChatId
        return draft and self._diagnosis["ready"]

    @Property(bool, notify=draftBlockedChanged)
    def draftBlocked(self) -> bool:
        """Something is missing and the open chat is a draft: only then the
        empty state replaces the timeline (a created chat keeps its history)."""
        draft = self.ctx is None or not self.ctx.app_state.openChatId
        return draft and not self._diagnosis["ready"]

    @Slot(str)
    def setChosenProvider(self, provider: str) -> None:
        """The composer tells which provider its model selector uses."""
        chosen = {"provider": provider} if provider else None
        if chosen != self._chosen:
            self._chosen = chosen
            self.refresh()

    @Slot()
    def refresh(self) -> None:
        """Re-reads the configuration (in a worker) and recomputes the diagnosis."""
        if self.ctx is None or self.ctx.service is None:
            return
        self._generation += 1
        generation = self._generation
        service, chosen = self.ctx.service, self._chosen

        def work():
            return diagnosis_dict(service.config_json(), chosen)

        def done(result):
            if generation == self._generation:
                self._apply(result)

        def failed(error):
            # The traceback is already in the local log (TaskRunner); keep
            # the previous diagnosis and record which refresh failed.
            if generation == self._generation:
                log_event("startup diagnosis refresh failed: %s" % error.get("code"))

        self.ctx.tasks.run(work, done, failed)

    def _apply(self, diagnosis: dict) -> None:
        if diagnosis == self._diagnosis:
            return
        was_setup = self.needsSetup
        self._diagnosis = diagnosis
        self.diagnosisChanged.emit()
        self.showGuideChanged.emit()
        self.draftBlockedChanged.emit()
        if was_setup != self.needsSetup:
            self.needsSetupChanged.emit()

    @Slot()
    def openSettings(self) -> None:
        """Opens Settings at the tab that fixes the diagnosis."""
        if self.ctx is not None:
            self.ctx.app_state.openSettingsAt(
                self._diagnosis["settingsTab"], self._diagnosis["target"])


# -- remembered window state (QSettings, stored outside the repo by Qt) ---------

def make_settings(application: str = "codeveil"):
    from PySide6.QtCore import QSettings

    return QSettings(ORGANIZATION, application)


def save_state(settings, window, app_state, chats=None) -> None:
    """Writes size, position, maximized, panels, theme, language and, with the
    chats bridge, the archived section and collapsible section states."""
    visibility = window.visibility()
    maximized = visibility == QWindow.Visibility.Maximized
    if visibility == QWindow.Visibility.Windowed:
        geometry = window.geometry()
        settings.setValue(
            "window/geometry",
            [geometry.x(), geometry.y(), geometry.width(), geometry.height()])
    settings.setValue("window/maximized", maximized)
    settings.setValue("ui/sideMenuOpen", app_state.sideMenuOpen)
    settings.setValue("ui/panelOpen", app_state.panelOpen)
    settings.setValue("ui/panelWidth", app_state.panelWidth)
    settings.setValue("ui/theme", app_state.theme)
    settings.setValue("ui/language", app_state.language)
    settings.setValue("ui/settingsTab", app_state.lastSettingsTab)
    settings.setValue("ui/fileWindowSize", app_state.fileWindowSize)
    settings.setValue("ui/fileWindowMaximized", app_state.fileWindowMaximized)
    if chats is not None:
        state = chats.ui_state()
        settings.setValue("ui/archivedExpanded", state["archivedExpanded"])
        settings.setValue("ui/section", state["section"])
        settings.remove("ui/sectionFlags")
        for key, value in state["flags"].items():
            settings.setValue("ui/sectionFlags/%s" % key, bool(value))
    settings.sync()


def keep_panels_saved(settings, app_state) -> None:
    """Saves the open/closed state of the side menu and the Context panel as
    soon as it changes, not only on a clean quit: a session that ends any
    other way (killed, crashed, logged off) still opens them as they were."""
    def save(key, read):
        settings.setValue(key, read())
        settings.sync()

    app_state.panelOpenChanged.connect(
        lambda: save("ui/panelOpen", lambda: app_state.panelOpen))
    app_state.sideMenuOpenChanged.connect(
        lambda: save("ui/sideMenuOpen", lambda: app_state.sideMenuOpen))


def _as_bool(value, default):
    if value is None:
        return default
    return value if isinstance(value, bool) else str(value).lower() == "true"


def restore_app_state(settings, app_state, chats=None) -> None:
    """Restores the UI state (before the window loads)."""
    app_state.setSideMenuOpen(_as_bool(settings.value("ui/sideMenuOpen"), app_state.sideMenuOpen))
    app_state.setPanelOpen(_as_bool(settings.value("ui/panelOpen"), app_state.panelOpen))
    try:
        app_state.panelWidth = int(settings.value("ui/panelWidth", app_state.panelWidth))
    except (TypeError, ValueError):
        pass
    theme = settings.value("ui/theme")
    if theme:
        app_state.setTheme(str(theme))
    language = settings.value("ui/language")
    if language:
        app_state.setLanguage(str(language))
    try:
        app_state.lastSettingsTab = int(settings.value("ui/settingsTab", 0))
    except (TypeError, ValueError):
        pass
    size = settings.value("ui/fileWindowSize")
    if isinstance(size, (list, tuple)) and len(size) == 2:
        app_state.fileWindowSize = list(size)
    app_state.fileWindowMaximized = _as_bool(settings.value("ui/fileWindowMaximized"), False)
    if chats is not None:
        settings.beginGroup("ui/sectionFlags")
        try:
            flags = {key: _as_bool(settings.value(key), False) for key in settings.allKeys()}
        finally:
            settings.endGroup()
        section = settings.value("ui/section")
        chats.restore_ui_state(_as_bool(settings.value("ui/archivedExpanded"), False), flags,
                               None if section is None else str(section))


def restore_window(settings, window) -> None:
    """Restores size, position and maximized state (after the window loads).
    A saved position outside every screen is ignored."""
    saved = settings.value("window/geometry")
    try:
        x, y, width, height = (int(v) for v in saved)
    except (TypeError, ValueError):
        saved = None
    if saved is not None:
        rect = QRect(x, y, width, height)
        visible = False
        for screen in QGuiApplication.screens():
            common = screen.availableGeometry().intersected(rect)
            if common.width() >= 100 and common.height() >= 50:
                visible = True
        if visible:
            window.setGeometry(rect)
    if _as_bool(settings.value("window/maximized"), False):
        window.showMaximized()
