import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"
import "../sidemenu"
import "dialogs"

// Left column: brand, "New chat", then one of two exclusive views (chat list or
// the context of the open chat) and Settings. Data comes from the `chats` bridge.
Rectangle {
    id: root
    color: Theme.panel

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

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 14
            Layout.bottomMargin: 10
            spacing: 8
            Rectangle { width: 10; height: 10; radius: 5; color: Theme.accent }
            Text {
                text: Qt.application.name
                font.family: Theme.sans
                font.pixelSize: 16
                font.weight: Font.DemiBold
                color: Theme.text
            }
        }

        AccentButton {
            Layout.fillWidth: true
            Layout.leftMargin: 12
            Layout.rightMargin: 12
            Layout.bottomMargin: 8
            iconName: "plus"
            text: I18n.tr("chat.new")
            onClicked: chats.newChat()
        }

        // The two views never show together.
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true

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

        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }

        Rectangle {
            Layout.fillWidth: true
            Layout.margins: 8
            implicitHeight: 34
            radius: Theme.radius
            color: settingsHover.hovered ? Theme.sunken : "transparent"
            HoverHandler { id: settingsHover; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: appState.openSettings(-1) }
            Row {
                anchors.verticalCenter: parent.verticalCenter
                x: 10
                spacing: 8
                Icon { anchors.verticalCenter: parent.verticalCenter; name: "settings"; size: 16; color: Theme.subtle }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: I18n.tr("topbar.settings")
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontBody
                    color: Theme.text
                }
            }
        }
    }

    BlockVersionsDialog { id: blockDialog }
}
