import QtQuick

// Window-level keyboard shortcuts. Enter and Ctrl+Enter belong to the composer.
Item {
    Shortcut { sequence: "Ctrl+N"; onActivated: ShellCommands.newChat() }
    Shortcut { sequence: "Ctrl+,"; onActivated: ShellCommands.openSettings() }
    Shortcut { sequence: "Ctrl+B"; onActivated: ShellCommands.toggleSideMenu() }
    Shortcut { sequence: "Ctrl+J"; onActivated: ShellCommands.togglePanel() }
    Shortcut { sequence: "Ctrl+Q"; onActivated: ShellCommands.quit() }
}
