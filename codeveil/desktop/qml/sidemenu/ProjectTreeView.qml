import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"
import "../screens/dialogs"

// The Projects group of the side menu: "New project", then the tree of
// projects > subprojects > chats (chats.projectTree, already flattened and
// filtered to the open nodes). Each project and subproject row has "+"
// (new chat there) and "..." (new subproject, rename, delete).
Flickable {
    id: root
    contentWidth: width
    contentHeight: column.implicitHeight + 8
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: AppScrollBar {}

    ColumnLayout {
        id: column
        x: 8
        width: root.width - 16
        spacing: 2

        // "New project"
        Rectangle {
            id: newProject
            objectName: "newProjectButton"
            Layout.fillWidth: true
            Layout.topMargin: 2
            implicitHeight: 32
            radius: Theme.radius
            color: newHover.hovered ? Theme.sunken : "transparent"
            border.width: activeFocus ? 2 : 0
            border.color: Theme.focusRing
            activeFocusOnTab: true
            Accessible.role: Accessible.Button
            Accessible.name: I18n.tr("projects.new")
            Accessible.onPressAction: chats.requestProjectDialog("newProject", "", "")
            Keys.onReturnPressed: chats.requestProjectDialog("newProject", "", "")
            Keys.onEnterPressed: chats.requestProjectDialog("newProject", "", "")
            Keys.onSpacePressed: chats.requestProjectDialog("newProject", "", "")
            HoverHandler { id: newHover; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: chats.requestProjectDialog("newProject", "", "") }
            Row {
                anchors.verticalCenter: parent.verticalCenter
                x: 10
                spacing: 8
                Icon { anchors.verticalCenter: parent.verticalCenter; name: "plus"; size: 13; color: Theme.subtle }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: I18n.tr("projects.new")
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontBody
                    color: Theme.subtle
                }
            }
        }

        Text {
            Layout.fillWidth: true
            Layout.topMargin: 8
            Layout.leftMargin: 10
            Layout.rightMargin: 10
            visible: chats.projectCount === 0
            wrapMode: Text.WordWrap
            text: I18n.tr("projects.empty")
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }

        Repeater {
            id: rows
            model: chats.projectTree
            delegate: Loader {
                id: slot
                required property var modelData
                Layout.fillWidth: true
                sourceComponent: modelData.kind === "chat" ? chatRow : nodeRow
            }
        }
    }

    Component {
        id: nodeRow
        ProjectNodeRow { node: parent ? parent.modelData : ({}) }
    }

    Component {
        id: chatRow
        Item {
            readonly property var row: parent ? parent.modelData : ({})
            implicitHeight: inner.implicitHeight
            ChatRow {
                id: inner
                x: 14 * (row.depth || 0)
                width: parent.width - x
                chatId: row.chatId || ""
                title: row.title || ""
                isNew: !!row.isNew
                archived: !!row.archived
                archivedAt: row.archivedAt || ""
                updatedAt: row.updatedAt || ""
                timeKey: row.timeKey || ""
                timeN: row.timeN || 0
                fresh: false
                working: !!row.working
                unread: !!row.unread
                place: ""
                iconName: "chat"
                onEditRequested: (id) => editDialog.show(id)
                onDeleteRequested: (id, title) => deleteDialog.show(id, title)
            }
        }
    }

    EditChatDialog { id: editDialog }
    DeleteChatDialog { id: deleteDialog }
}
