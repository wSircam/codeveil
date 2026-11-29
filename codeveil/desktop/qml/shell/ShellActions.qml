import QtQuick
import "../theme"

// Window-level keyboard shortcuts. Owned by the startup and shell work package
// (menu bar actions and window state restore also go in this folder).
Item {
    Shortcut { sequence: "Ctrl+,"; onActivated: appState.openSettings(-1) }
    Shortcut { sequence: "Ctrl+B"; onActivated: appState.sideMenuOpen = !appState.sideMenuOpen }
}
