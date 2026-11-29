import QtQuick
import QtQuick.Controls
import "../theme"
import "../components"

// File, View and Help menus, styled with the theme.
MenuBar {
    id: bar
    implicitHeight: 28

    background: Rectangle {
        color: Theme.bg
        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: 1
            color: Theme.border
        }
    }

    delegate: MenuBarItem {
        id: item
        implicitHeight: 28
        contentItem: Text {
            text: item.text
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            color: Theme.text
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: 4
            color: item.highlighted || item.hovered ? Theme.sunken : "transparent"
        }
    }

    AppMenu {
        title: I18n.tr("desktop.menu.file")
        AppMenuItem { text: I18n.tr("desktop.menu.newChat"); hint: "Ctrl+N"; onTriggered: ShellCommands.newChat() }
        AppMenuItem { text: I18n.tr("desktop.menu.settings"); hint: "Ctrl+,"; onTriggered: ShellCommands.openSettings() }
        MenuSeparator {
            padding: 4
            contentItem: Rectangle { implicitHeight: 1; color: Theme.border }
        }
        AppMenuItem { text: I18n.tr("desktop.menu.quit"); hint: "Ctrl+Q"; onTriggered: ShellCommands.quit() }
    }

    AppMenu {
        title: I18n.tr("desktop.menu.view")
        AppMenuItem { text: I18n.tr("desktop.menu.toggleSideMenu"); hint: "Ctrl+B"; onTriggered: ShellCommands.toggleSideMenu() }
        AppMenuItem { text: I18n.tr("desktop.menu.togglePanel"); hint: "Ctrl+J"; onTriggered: ShellCommands.togglePanel() }
        AppMenu {
            title: I18n.tr("desktop.menu.theme")
            AppMenuItem {
                text: I18n.tr("settings.appearance.themeAuto")
                checkedMark: appState.theme === "system"
                onTriggered: appState.setTheme("system")
            }
            AppMenuItem {
                text: I18n.tr("settings.appearance.themeLight")
                checkedMark: appState.theme === "light"
                onTriggered: appState.setTheme("light")
            }
            AppMenuItem {
                text: I18n.tr("settings.appearance.themeDark")
                checkedMark: appState.theme === "dark"
                onTriggered: appState.setTheme("dark")
            }
        }
    }

    AppMenu {
        title: I18n.tr("desktop.menu.help")
        AppMenuItem { text: I18n.tr("desktop.menu.about"); onTriggered: aboutDialog.open() }
    }

    Popup {
        id: aboutDialog
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        padding: 20
        width: 360
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        Overlay.modal: Rectangle { color: "#66000000" }
        background: Rectangle {
            radius: Theme.radiusLarge
            color: Theme.panel
            border.color: Theme.border
        }
        contentItem: Column {
            spacing: 14
            Text {
                text: I18n.tr("desktop.menu.aboutTitle")
                font.family: Theme.sans
                font.pixelSize: 16
                font.weight: Font.DemiBold
                color: Theme.text
            }
            Text {
                width: parent.width
                wrapMode: Text.Wrap
                text: I18n.tr("desktop.menu.aboutBody", { version: startup.version })
                font.family: Theme.sans
                font.pixelSize: Theme.fontBody
                color: Theme.subtle
            }
        }
    }
}
