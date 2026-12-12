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
    required property bool archived
    required property string archivedAt
    required property string updatedAt
    required property string timeKey
    required property int timeN
    required property bool fresh

    signal editRequested(string chatId)
    signal deleteRequested(string chatId, string title)

    readonly property string displayTitle: isNew ? I18n.tr("chat.new") : (title !== "" ? title : chatId)
    readonly property bool selected: appState.openChatId === chatId
    readonly property string timeText: archived
        ? I18n.tr("chatList.archivedLine", { date: archivedAt.substring(0, 10) })
        : (timeKey !== "" ? I18n.tr(timeKey, { n: timeN }) : updatedAt.substring(0, 10))

    // A chat that arrives while the list is shown grows in from 0 height, so
    // the rows below slide down instead of jumping.
    property real grow: fresh && Theme.motion ? 0 : 1
    implicitHeight: 48 * grow
    opacity: grow
    clip: grow < 1
    Component.onCompleted: if (grow < 1) growIn.start()
    NumberAnimation on grow {
        id: growIn
        running: false
        to: 1
        duration: Theme.slideMs
        easing.type: Theme.ease
    }
    radius: Theme.radius
    color: selected ? Theme.accentSoft : (hover.hovered ? Theme.sunken : "transparent")
    Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.hoverMs } }
    border.width: activeFocus ? 2 : 0
    border.color: Theme.focusRing
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: root.displayTitle + ", " + root.timeText
    Accessible.selectable: true
    Accessible.selected: root.selected
    Accessible.onPressAction: chats.openChat(root.chatId)
    Keys.onReturnPressed: chats.openChat(root.chatId)
    Keys.onEnterPressed: chats.openChat(root.chatId)
    Keys.onSpacePressed: chats.openChat(root.chatId)
    Keys.onMenuPressed: actionsMenu.popup(moreButton.x + moreButton.width - actionsMenu.implicitWidth,
                                           moreButton.y + moreButton.height + 2)

    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
    TapHandler { onTapped: chats.openChat(root.chatId) }
    TapHandler {
        acceptedButtons: Qt.RightButton
        onTapped: (point) => actionsMenu.popup(point.position.x, point.position.y)
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 10
        anchors.rightMargin: 40
        spacing: 3
        Item { Layout.fillHeight: true }
        Text {
            Layout.fillWidth: true
            text: root.displayTitle
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            font.weight: root.selected ? Font.Medium : Font.Normal
            color: Theme.text
        }
        RowLayout {
            spacing: 6
            Text {
                text: root.timeText
                font.family: Theme.sans
                font.pixelSize: 11
                color: Theme.subtle
            }
        }
        Item { Layout.fillHeight: true }
    }

    function focusRow() { forceActiveFocus() }

    // "..." button: shown on hover, with the keyboard focus or while its menu is open.
    IconButton {
        id: moreButton
        anchors.right: parent.right
        anchors.rightMargin: 6
        anchors.verticalCenter: parent.verticalCenter
        iconName: "more"
        tip: I18n.tr("menu.chatActions")
        opacity: hover.hovered || activeFocus || actionsMenu.visible ? 1 : 0
        Behavior on opacity { NumberAnimation { easing.type: Theme.ease; duration: Theme.fastMs } }
        Accessible.name: I18n.tr("menu.chatActionsFor", { name: root.displayTitle })
        onClicked: actionsMenu.popup(x + width - actionsMenu.implicitWidth, y + height + 2)
    }

    ChatActionsMenu {
        id: actionsMenu
        chatId: root.chatId
        chatTitle: root.isNew ? "" : root.title
        archived: root.archived
        onEditRequested: (id) => root.editRequested(id)
        onDeleteRequested: (id, title) => root.deleteRequested(id, title)
    }
}
