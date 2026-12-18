"""Small shared state exposed to QML as the context property appState.

Screens read the properties and change them through the slots (or by
assigning the property from QML). Nothing here touches the core.
"""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtGui import QGuiApplication, Qt

from ..ui_logic.settings import SETTINGS_SECTIONS

THEMES = ("system", "light", "dark")
# Tabs of the Context side panel: attachments, and the preview/review.
CONTEXT_TABS = ("files", "names", "review")
MIN_PANEL_WIDTH = 280
MAX_PANEL_WIDTH = 10000  # the window limits it (menu.panel_width_max)


class AppState(QObject):
    """openChatId, panelOpen, sideMenuOpen, theme, language and the derived dark."""

    openChatIdChanged = Signal()
    panelOpenChanged = Signal()
    contextTabChanged = Signal()
    sideMenuOpenChanged = Signal()
    themeChanged = Signal()
    languageChanged = Signal()
    darkChanged = Signal()
    panelWidthChanged = Signal()
    settingsOpenChanged = Signal()
    settingsTabChanged = Signal()
    lastSettingsTabChanged = Signal()
    draftPlaceChanged = Signal()
    fileWindowChanged = Signal()
    # A sent pull request file was clicked in the chat (its name): the
    # right panel opens its compare window.
    sentFileRequested = Signal(str)
    # A code block of an answer that fixes lines of a sent pull request
    # file asks for its Before / After window (file name, the fix's code).
    fixRequested = Signal(str, str)

    DEFAULT_PANEL_WIDTH = 420

    def __init__(self, translator, parent=None):
        super().__init__(parent)
        self._translator = translator
        self._open_chat_id = ""
        self._panel_open = False
        self._context_tab = CONTEXT_TABS[0]
        self._side_menu_open = True
        self._theme = "system"
        self._panel_width = self.DEFAULT_PANEL_WIDTH
        self._settings_open = False
        self._settings_tab = -1
        self._settings_target: dict = {}
        self._last_settings_tab = 0
        # Project and subproject the draft chat is saved in ("" none).
        self._draft_place = {"projectId": "", "subprojectId": ""}
        self._file_window = [0, 0]
        self._file_window_maximized = False
        self._dark = self._compute_dark()
        translator.languageChanged.connect(self.languageChanged)
        hints = QGuiApplication.styleHints()
        if hints is not None:
            hints.colorSchemeChanged.connect(self._refresh_dark)

    # -- dark (derived from theme and the OS color scheme) ---------------------
    def _compute_dark(self) -> bool:
        if self._theme == "dark":
            return True
        if self._theme == "light":
            return False
        hints = QGuiApplication.styleHints()
        return hints is not None and hints.colorScheme() == Qt.ColorScheme.Dark

    def _refresh_dark(self, *_args) -> None:
        dark = self._compute_dark()
        if dark != self._dark:
            self._dark = dark
            self.darkChanged.emit()

    @Property(bool, notify=darkChanged)
    def dark(self) -> bool:
        return self._dark

    # -- openChatId ("" means a new, unsaved chat) -----------------------------
    def _get_open_chat_id(self) -> str:
        return self._open_chat_id

    def _set_open_chat_id(self, value: str) -> None:
        if value != self._open_chat_id:
            self._open_chat_id = value
            self.openChatIdChanged.emit()

    openChatId = Property(str, _get_open_chat_id, _set_open_chat_id, notify=openChatIdChanged)

    # -- draftPlace (where the draft chat will be saved) ---------------------------
    def _get_draft_place(self) -> dict:
        return dict(self._draft_place)

    def _set_draft_place(self, value) -> None:
        value = dict(value or {})
        place = {"projectId": str(value.get("projectId") or ""),
                 "subprojectId": str(value.get("subprojectId") or "")}
        if not place["projectId"]:
            place["subprojectId"] = ""
        if place != self._draft_place:
            self._draft_place = place
            self.draftPlaceChanged.emit()

    draftPlace = Property("QVariantMap", _get_draft_place, _set_draft_place,
                          notify=draftPlaceChanged)

    @Slot(str, str)
    def setDraftPlace(self, project_id: str, subproject_id: str) -> None:
        self._set_draft_place({"projectId": project_id, "subprojectId": subproject_id})

    # -- panelOpen -------------------------------------------------------------
    def _get_panel_open(self) -> bool:
        return self._panel_open

    def _set_panel_open(self, value: bool) -> None:
        if bool(value) != self._panel_open:
            self._panel_open = bool(value)
            self.panelOpenChanged.emit()

    panelOpen = Property(bool, _get_panel_open, _set_panel_open, notify=panelOpenChanged)

    # -- contextTab (tab shown in the Context panel) --------------------------------
    def _get_context_tab(self) -> str:
        return self._context_tab

    def _set_context_tab(self, value: str) -> None:
        if value in CONTEXT_TABS and value != self._context_tab:
            self._context_tab = value
            self.contextTabChanged.emit()

    contextTab = Property(str, _get_context_tab, _set_context_tab, notify=contextTabChanged)

    # -- sideMenuOpen ------------------------------------------------------------
    def _get_side_menu_open(self) -> bool:
        return self._side_menu_open

    def _set_side_menu_open(self, value: bool) -> None:
        if bool(value) != self._side_menu_open:
            self._side_menu_open = bool(value)
            self.sideMenuOpenChanged.emit()

    sideMenuOpen = Property(
        bool, _get_side_menu_open, _set_side_menu_open, notify=sideMenuOpenChanged)

    # -- theme (system, light or dark) --------------------------------------------
    def _get_theme(self) -> str:
        return self._theme

    def _set_theme(self, value: str) -> None:
        if value in THEMES and value != self._theme:
            self._theme = value
            self.themeChanged.emit()
            self._refresh_dark()

    theme = Property(str, _get_theme, _set_theme, notify=themeChanged)

    # -- language (delegated to the translator) --------------------------------------
    def _get_language(self) -> str:
        return self._translator.language

    def _set_language(self, value: str) -> None:
        self._translator.setLanguage(value)

    language = Property(str, _get_language, _set_language, notify=languageChanged)

    # -- panelWidth ----------------------------------------------------------------
    def _get_panel_width(self) -> int:
        return self._panel_width

    def _set_panel_width(self, value: int) -> None:
        value = max(MIN_PANEL_WIDTH, min(MAX_PANEL_WIDTH, int(value)))
        if value != self._panel_width:
            self._panel_width = value
            self.panelWidthChanged.emit()

    @Property(int, constant=True)
    def defaultPanelWidth(self) -> int:
        return self.DEFAULT_PANEL_WIDTH

    panelWidth = Property(int, _get_panel_width, _set_panel_width, notify=panelWidthChanged)

    # -- file window size (the code / how it is sent window) ------------------------
    # [width, height] as the user dragged it ([0, 0]: the default size), and
    # whether it fills the main window. The window still fits the screen.
    def _get_file_window(self) -> list:
        return list(self._file_window)

    def _set_file_window(self, value) -> None:
        try:
            size = [max(0, int(value[0])), max(0, int(value[1]))]
        except (TypeError, ValueError, IndexError):
            return
        if size != self._file_window:
            self._file_window = size
            self.fileWindowChanged.emit()

    fileWindowSize = Property("QVariantList", _get_file_window, _set_file_window,
                              notify=fileWindowChanged)

    def _get_file_window_maximized(self) -> bool:
        return self._file_window_maximized

    def _set_file_window_maximized(self, value: bool) -> None:
        if bool(value) != self._file_window_maximized:
            self._file_window_maximized = bool(value)
            self.fileWindowChanged.emit()

    fileWindowMaximized = Property(bool, _get_file_window_maximized, _set_file_window_maximized,
                                   notify=fileWindowChanged)

    # -- settings dialog: open flag and requested tab (-1 = last used) --------------
    def _get_settings_open(self) -> bool:
        return self._settings_open

    def _set_settings_open(self, value: bool) -> None:
        if bool(value) != self._settings_open:
            self._settings_open = bool(value)
            self.settingsOpenChanged.emit()

    settingsOpen = Property(
        bool, _get_settings_open, _set_settings_open, notify=settingsOpenChanged)

    @Property(int, notify=settingsTabChanged)
    def settingsTab(self) -> int:
        return self._settings_tab

    # -- last Settings tab used (remembered across restarts by startup.save_state) --
    def _get_last_settings_tab(self) -> int:
        return self._last_settings_tab

    def _set_last_settings_tab(self, value: int) -> None:
        value = max(0, min(len(SETTINGS_SECTIONS) - 1, int(value)))
        if value != self._last_settings_tab:
            self._last_settings_tab = value
            self.lastSettingsTabChanged.emit()

    lastSettingsTab = Property(
        int, _get_last_settings_tab, _set_last_settings_tab, notify=lastSettingsTabChanged)

    # -- slots -----------------------------------------------------------------------
    @Slot(str)
    def openSentFile(self, name: str) -> None:
        self.sentFileRequested.emit(name)

    @Slot(str, str)
    def openFix(self, name: str, code: str) -> None:
        self.fixRequested.emit(name, code)

    @Slot(str)
    def setOpenChatId(self, chat_id: str) -> None:
        self._set_open_chat_id(chat_id)

    @Slot(bool)
    def setPanelOpen(self, value: bool) -> None:
        self._set_panel_open(value)

    @Slot(str)
    def setContextTab(self, tab: str) -> None:
        self._set_context_tab(tab)

    @Slot(str)
    def showContext(self, tab: str) -> None:
        """Opens the Context panel at a tab ("files", "names" or "review")."""
        self._set_context_tab(tab)
        self._set_panel_open(True)

    @Slot()
    def togglePanel(self) -> None:
        self._set_panel_open(not self._panel_open)

    @Slot(bool)
    def setSideMenuOpen(self, value: bool) -> None:
        self._set_side_menu_open(value)

    @Slot()
    def toggleSideMenu(self) -> None:
        self._set_side_menu_open(not self._side_menu_open)

    @Slot(str)
    def setTheme(self, value: str) -> None:
        self._set_theme(value)

    @Slot(str)
    def setLanguage(self, value: str) -> None:
        self._set_language(value)

    @Slot(int)
    def openSettings(self, tab: int = -1) -> None:
        self._settings_target = {}
        self._open_settings(tab)

    @Slot(int, "QVariantMap")
    def openSettingsAt(self, tab: int, target: dict) -> None:
        """Opens Settings at `tab` and asks the page to open `target` (a
        startup_settings_target dict: a new provider card, or a provider's
        card with the key or the models in focus)."""
        self._settings_target = dict(target or {})
        self._open_settings(tab)

    @Slot(result="QVariantMap")
    def takeSettingsTarget(self) -> dict:
        """The pending target of openSettingsAt, once (then it is cleared)."""
        target, self._settings_target = self._settings_target, {}
        return target

    def _open_settings(self, tab: int) -> None:
        if tab != self._settings_tab:
            self._settings_tab = tab
            self.settingsTabChanged.emit()
        self._set_settings_open(True)

    @Slot()
    def closeSettings(self) -> None:
        self._set_settings_open(False)
