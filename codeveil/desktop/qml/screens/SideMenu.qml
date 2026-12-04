import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"
import "../sidemenu"
import "dialogs"

// Left column. Narrow: an icon rail (New chat, Chats, Archived, Theme, Settings).
// Wide: brand, the same entries with text, the chat list or the context of the
// open chat, and Theme/Settings at the bottom. Data comes from the `chats` bridge.
Rectangle {
    id: root
    color: Theme.panel

    // Follows the animated width, so the content switches smoothly.
    readonly property bool expanded: width > 160
    readonly property string themeIcon: appState.theme === "light" ? "sun"
                                       : (appState.theme === "dark" ? "moon" : "monitor")
    readonly property string themeName: appState.theme === "light" ? I18n.tr("settings.appearance.themeLight")
                                       : (appState.theme === "dark" ? I18n.tr("settings.appearance.themeDark")
                                                                    : I18n.tr("settings.appearance.themeAuto"))
    readonly property string themeTip: I18n.tr("desktop.rail.theme", { mode: themeName })

    function cycleTheme() {
        appState.setTheme(appState.theme === "system" ? "light" : (appState.theme === "light" ? "dark" : "system"))
    }
    function showChats() {
        appState.setSideMenuOpen(true)
        chats.showList()
    }
    function showArchived() {
        appState.setSideMenuOpen(true)
        chats.showList()
        chats.archivedExpanded = true
    }

    Rectangle {
        anchors.right: parent.right
        width: 1
        height: parent.height
        color: Theme.border
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.rightMargin: 1
        spacing: 0

        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: 44
            Rectangle {
                x: root.expanded ? 14 : (parent.width - width) / 2
                anchors.verticalCenter: parent.verticalCenter
                width: 10; height: 10; radius: 5
                color: Theme.accent
            }
            Text {
                x: 32
                anchors.verticalCenter: parent.verticalCenter
                visible: root.expanded
                text: Qt.application.name
                font.family: Theme.sans
                font.pixelSize: 16
                font.weight: Font.DemiBold
                color: Theme.text
            }
        }

        NavItem {
            Layout.fillWidth: true
            Layout.leftMargin: 8
            Layout.rightMargin: 8
            Layout.bottomMargin: 4
            accent: true
            expanded: root.expanded
            iconName: "plus"
            text: I18n.tr("chat.new")
            tip: I18n.tr("chat.new")
            onClicked: chats.newChat()
        }
        NavItem {
            Layout.fillWidth: true
            Layout.leftMargin: 8
            Layout.rightMargin: 8
            Layout.bottomMargin: 4
            expanded: root.expanded
            iconName: "chat"
            text: I18n.tr("sideMenu.chats")
            tip: I18n.tr("sideMenu.chats")
            onClicked: root.showChats()
        }
        NavItem {
            Layout.fillWidth: true
            Layout.leftMargin: 8
            Layout.rightMargin: 8
            Layout.bottomMargin: 8
            expanded: root.expanded
            iconName: "archive"
            text: I18n.tr("desktop.rail.archived")
            tip: I18n.tr("desktop.rail.archived")
            onClicked: root.showArchived()
        }

        // The two views never show together; both hide in the rail.
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            visible: root.expanded

            ChatListView {
                anchors.fill: parent
                visible: chats.menuView === "list"
            }
            ContextView {
                anchors.fill: parent
                visible: chats.menuView === "context"
                onFragmentClicked: (blockId, name) => blockDialog.show(blockId, name)
            }
        }
        Item { Layout.fillHeight: true; visible: !root.expanded }

        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }

        NavItem {
            Layout.fillWidth: true
            Layout.leftMargin: 8
            Layout.rightMargin: 8
            Layout.topMargin: 4
            expanded: root.expanded
            iconName: root.themeIcon
            text: root.themeTip
            tip: root.themeTip
            onClicked: root.cycleTheme()
        }
        NavItem {
            Layout.fillWidth: true
            Layout.leftMargin: 8
            Layout.rightMargin: 8
            Layout.bottomMargin: 4
            expanded: root.expanded
            iconName: "settings"
            text: I18n.tr("topbar.settings")
            tip: I18n.tr("topbar.settings")
            onClicked: appState.openSettings(-1)
        }
    }

    BlockVersionsDialog { id: blockDialog; objectName: "blockVersionsDialog" }
}
