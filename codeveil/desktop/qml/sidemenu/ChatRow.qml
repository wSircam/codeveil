import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// One entry of the chat list. Roles come from ChatListModel.
Rectangle {
    id: root
    required property string chatId
    required property string title
    required property bool isNew
    required property string profile
    required property bool archived
    required property string archivedAt
    required property string updatedAt
    required property string timeKey
    required property int timeN

    readonly property bool selected: appState.openChatId === chatId
    readonly property string timeText: archived
        ? I18n.tr("chatList.archivedLine", { date: archivedAt.substring(0, 10) })
        : (timeKey !== "" ? I18n.tr(timeKey, { n: timeN }) : updatedAt.substring(0, 10))

    implicitHeight: 48
    radius: Theme.radius
    color: selected ? Theme.accentSoft : (hover.hovered ? Theme.sunken : "transparent")
    Behavior on color { ColorAnimation { duration: 90 } }

    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
    TapHandler { onTapped: chats.openChat(root.chatId) }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 10
        anchors.rightMargin: 10
        spacing: 3
        Item { Layout.fillHeight: true }
        Text {
            Layout.fillWidth: true
            text: root.isNew ? I18n.tr("chat.new") : (root.title !== "" ? root.title : root.chatId)
            elide: Text.ElideRight
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            font.weight: root.selected ? Font.Medium : Font.Normal
            color: Theme.text
        }
        RowLayout {
            spacing: 6
            Badge { visible: root.profile !== ""; text: root.profile }
            Text {
                text: root.timeText
                font.family: Theme.sans
                font.pixelSize: 11
                color: Theme.subtle
            }
        }
        Item { Layout.fillHeight: true }
    }
}
