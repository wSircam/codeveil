import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"
import "../screens/dialogs"

// One list of the side menu: the active chats, or the archived ones
// (`archived`), each in its own section.
Flickable {
    id: root
    property bool archived: false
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
            visible: root.archived ? chats.archivedCount === 0 : chats.emptyKey !== ""
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            text: root.archived ? I18n.tr("desktop.sideMenu.noArchived")
                  : (chats.emptyKey !== "" ? I18n.tr(chats.emptyKey) : "")
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            color: Theme.subtle
        }

        Repeater {
            id: activeRows
            model: root.archived ? null : chats.model
            delegate: ChatRow {
                Layout.fillWidth: true
                onEditRequested: (id) => editDialog.show(id)
                onDeleteRequested: (id, title) => deleteDialog.show(id, title)
            }
        }

        Text {
            Layout.fillWidth: true
            Layout.leftMargin: 4
            Layout.bottomMargin: 4
            visible: root.archived && chats.archivedCount > 0
            wrapMode: Text.WordWrap
            text: I18n.tr("archived.note")
            font.family: Theme.sans
            font.pixelSize: 11
            color: Theme.subtle
        }

        Repeater {
            id: archivedRows
            model: root.archived ? chats.archivedModel : null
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
