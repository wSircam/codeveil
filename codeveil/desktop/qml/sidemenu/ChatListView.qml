import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"
import "../screens/dialogs"

// List view of the side menu: active chats and the collapsible archived section.
Flickable {
    id: root
    contentWidth: width
    contentHeight: column.implicitHeight + 8
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: AppScrollBar {}

    // Keyboard focus after archive, unarchive or delete: the first of the
    // requested chats that still has a row (the moved chat, then its neighbours).
    function focusFirstOf(ids) {
        for (const id of ids) {
            for (const repeater of [activeRows, archivedRows]) {
                for (let i = 0; i < repeater.count; i++) {
                    const row = repeater.itemAt(i)
                    if (row && row.chatId === id) {
                        row.forceActiveFocus()
                        root.ensureVisible(row)
                        return
                    }
                }
            }
        }
    }
    function ensureVisible(item) {
        const y = item.mapToItem(contentItem, 0, 0).y
        if (y < contentY) contentY = y
        else if (y + item.height > contentY + height) contentY = y + item.height - height
    }

    Connections {
        target: chats
        function onFocusChatRequested(ids) { focusTimer.ids = ids; focusTimer.restart() }
    }
    // Waits for the repeaters to rebuild and the closing dialog to hand back its focus.
    Timer {
        id: focusTimer
        property var ids: []
        interval: 80
        onTriggered: root.focusFirstOf(ids)
    }

    ColumnLayout {
        id: column
        x: 8
        width: root.width - 16
        spacing: 2

        Text {
            Layout.fillWidth: true
            Layout.topMargin: 14
            visible: chats.emptyKey !== ""
            horizontalAlignment: Text.AlignHCenter
            text: chats.emptyKey !== "" ? I18n.tr(chats.emptyKey) : ""
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            color: Theme.subtle
        }

        Repeater {
            id: activeRows
            model: chats.model
            delegate: ChatRow {
                Layout.fillWidth: true
                onEditRequested: (id) => editDialog.show(id)
                onDeleteRequested: (id, title) => deleteDialog.show(id, title)
            }
        }

        // Archived section (open/closed state is remembered for the session).
        Item {
            Layout.fillWidth: true
            Layout.topMargin: 8
            visible: chats.archivedCount > 0
            implicitHeight: 28
            activeFocusOnTab: true
            Accessible.role: Accessible.Button
            Accessible.name: I18n.tr("desktop.sideMenu.archived", { count: chats.archivedCount })
            Accessible.checkable: true
            Accessible.checked: chats.archivedExpanded
            Accessible.onPressAction: chats.archivedExpanded = !chats.archivedExpanded
            Keys.onReturnPressed: chats.archivedExpanded = !chats.archivedExpanded
            Keys.onEnterPressed: chats.archivedExpanded = !chats.archivedExpanded
            Keys.onSpacePressed: chats.archivedExpanded = !chats.archivedExpanded
            Rectangle {
                anchors.fill: parent
                radius: Theme.radius
                color: "transparent"
                border.width: 2
                border.color: Theme.focusRing
                visible: parent.activeFocus
            }
            Row {
                anchors.verticalCenter: parent.verticalCenter
                x: 4
                spacing: 6
                Icon {
                    anchors.verticalCenter: parent.verticalCenter
                    name: "chevronRight"; size: 12; color: Theme.subtle
                    rotation: chats.archivedExpanded ? 90 : 0
                    Behavior on rotation { NumberAnimation { duration: Theme.animMs; easing.type: Easing.OutCubic } }
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: I18n.tr("desktop.sideMenu.archived", { count: chats.archivedCount })
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontSmall
                    font.weight: Font.Medium
                    color: Theme.subtle
                }
            }
            TapHandler { onTapped: chats.archivedExpanded = !chats.archivedExpanded }
            HoverHandler { cursorShape: Qt.PointingHandCursor }
        }

        Text {
            Layout.fillWidth: true
            Layout.leftMargin: 4
            visible: chats.archivedCount > 0 && chats.archivedExpanded
            wrapMode: Text.WordWrap
            text: I18n.tr("archived.note")
            font.family: Theme.sans
            font.pixelSize: 11
            color: Theme.subtle
        }

        Repeater {
            id: archivedRows
            model: chats.archivedExpanded ? chats.archivedModel : null
            delegate: ChatRow {
                Layout.fillWidth: true
                onEditRequested: (id) => editDialog.show(id)
                onDeleteRequested: (id, title) => deleteDialog.show(id, title)
            }
        }
    }

    EditChatDialog { id: editDialog }
    DeleteChatDialog { id: deleteDialog }
}
