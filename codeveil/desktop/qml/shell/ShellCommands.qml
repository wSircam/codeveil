pragma Singleton
import QtQuick

// The window-level commands, shared by the menu bar and the shortcuts.
QtObject {
    function newChat() {
        appState.setOpenChatId("")
        events.chatOpened("")
    }
    function openSettings() { appState.openSettings(-1) }
    function toggleSideMenu() { appState.toggleSideMenu() }
    function togglePanel() { appState.togglePanel() }
    function quit() { Qt.quit() }
}
