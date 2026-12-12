import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Context view of the open chat: back button and title. The fragments sent
// are listed in the Context panel (Files tab) and the pending NEW_ names in
// its Names tab.
Flickable {
    id: root

    readonly property var chat: chats.current

    contentWidth: width
    contentHeight: column.implicitHeight + 12
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: AppScrollBar {}

    ColumnLayout {
        id: column
        x: 12
        width: root.width - 24
        spacing: 8

        // "<- Chats"
        Rectangle {
            Layout.fillWidth: true
            Layout.topMargin: 4
            implicitHeight: 30
            radius: Theme.radius
            color: backHover.hovered ? Theme.sunken : "transparent"
            border.width: activeFocus ? 2 : 0
            border.color: Theme.focusRing
            activeFocusOnTab: true
            Keys.onReturnPressed: chats.showList()
            Keys.onEnterPressed: chats.showList()
            Keys.onSpacePressed: chats.showList()
            Accessible.onPressAction: chats.showList()
            HoverHandler { id: backHover; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: chats.showList() }
            Accessible.role: Accessible.Button
            Accessible.name: I18n.tr("context.backLabel")
            Row {
                anchors.verticalCenter: parent.verticalCenter
                x: 6
                spacing: 6
                Icon { anchors.verticalCenter: parent.verticalCenter; name: "back"; size: 14; color: Theme.subtle }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: I18n.tr("sideMenu.chats")
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontBody
                    color: Theme.text
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Text {
                Layout.fillWidth: true
                text: root.chat.isNew ? I18n.tr("chat.new") : (root.chat.title || "")
                textFormat: Text.PlainText
                wrapMode: Text.WordWrap
                font.family: Theme.sans
                font.pixelSize: 15
                font.weight: Font.DemiBold
                color: Theme.text
            }
        }

        Text {
            Layout.fillWidth: true
            visible: !!root.chat.isArchived
            wrapMode: Text.WordWrap
            text: I18n.tr("chat.archivedReadOnly")
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }
    }
}
