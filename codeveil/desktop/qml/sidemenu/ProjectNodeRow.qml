import QtQuick
import QtQuick.Controls
import "../theme"
import "../components"

// A project, subproject or "Archived" row of the Projects tree. Click (or
// Right / Left) opens and closes it; "+" starts a new chat there and "..."
// holds new subproject, rename and delete.
Rectangle {
    id: root
    property var node: ({})
    readonly property string kind: node.kind || ""
    readonly property bool container: kind === "project" || kind === "subproject"
    readonly property string label: kind === "archived" ? I18n.tr("desktop.rail.archived") : (node.name || "")

    implicitHeight: 34
    radius: Theme.radius
    color: hover.hovered ? Theme.sunken : "transparent"
    Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.hoverMs } }
    border.width: activeFocus ? 2 : 0
    border.color: Theme.focusRing
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: root.label + ", " + I18n.tr("projects.count", { count: node.count || 0 })
    Accessible.checkable: true
    Accessible.checked: !!node.expanded
    Accessible.onPressAction: toggle()
    Keys.onReturnPressed: toggle()
    Keys.onEnterPressed: toggle()
    Keys.onSpacePressed: toggle()
    Keys.onRightPressed: chats.setExpanded(node.id, true)
    Keys.onLeftPressed: chats.setExpanded(node.id, false)
    Keys.onMenuPressed: if (root.container) menu.popup(moreButton.x, moreButton.y + moreButton.height + 2)

    function toggle() { chats.setExpanded(node.id, !node.expanded) }

    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
    TapHandler { onTapped: root.toggle() }
    TapHandler {
        acceptedButtons: Qt.RightButton
        enabled: root.container
        onTapped: (point) => menu.popup(point.position.x, point.position.y)
    }

    Row {
        anchors.verticalCenter: parent.verticalCenter
        x: 8 + 14 * (node.depth || 0)
        width: parent.width - x - (root.container ? 68 : 8)
        spacing: 7
        Icon {
            anchors.verticalCenter: parent.verticalCenter
            name: "chevronRight"
            size: 11
            color: Theme.subtle
            rotation: node.expanded ? 90 : 0
            Behavior on rotation { NumberAnimation { duration: Theme.animMs; easing.type: Theme.ease } }
        }
        Icon {
            anchors.verticalCenter: parent.verticalCenter
            name: root.kind === "project" ? "folder" : (root.kind === "subproject" ? "subfolder" : "archive")
            size: 14
            color: root.kind === "archived" ? Theme.subtle : Theme.text
        }
        Text {
            id: nameText
            anchors.verticalCenter: parent.verticalCenter
            width: Math.min(implicitWidth, parent.width - 60)
            text: root.label
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.family: Theme.sans
            font.pixelSize: root.kind === "archived" ? Theme.fontSmall : Theme.fontBody
            font.weight: root.kind === "project" ? Font.Medium : Font.Normal
            color: root.kind === "archived" ? Theme.subtle : Theme.text
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            visible: (node.count || 0) > 0
            text: String(node.count || 0)
            font.family: Theme.sans
            font.pixelSize: 11
            color: Theme.subtle
        }
    }

    // "+" and "...": shown on hover, with the keyboard focus or while the menu is open.
    Row {
        visible: root.container
        anchors.right: parent.right
        anchors.rightMargin: 4
        anchors.verticalCenter: parent.verticalCenter
        spacing: 0
        opacity: hover.hovered || root.activeFocus || menu.visible || addButton.activeFocus
                 || moreButton.activeFocus ? 1 : 0
        Behavior on opacity { NumberAnimation { easing.type: Theme.ease; duration: Theme.fastMs } }
        IconButton {
            id: addButton
            objectName: "newChatHere"
            iconName: "plus"
            iconSize: 14
            implicitWidth: 28
            implicitHeight: 28
            tip: I18n.tr("projects.newChatIn", { name: root.label })
            onClicked: chats.newChatIn(node.projectId, node.subprojectId)
        }
        IconButton {
            id: moreButton
            iconName: "more"
            implicitWidth: 28
            implicitHeight: 28
            tip: I18n.tr("projects.actionsFor", { name: root.label })
            onClicked: menu.popup(x, y + height + 2)
        }
    }

    AppMenu {
        id: menu
        AppMenuItem {
            text: I18n.tr("projects.newChat")
            onTriggered: chats.newChatIn(node.projectId, node.subprojectId)
        }
        AppMenuItem {
            visible: root.kind === "project"
            height: visible ? implicitHeight : 0
            text: I18n.tr("projects.newSubproject")
            onTriggered: chats.requestProjectDialog("newSubproject", node.projectId, "")
        }
        AppMenuItem {
            text: I18n.tr("projects.rename")
            onTriggered: chats.requestProjectDialog(
                root.kind === "project" ? "renameProject" : "renameSubproject",
                node.projectId, node.subprojectId)
        }
        AppMenuItem {
            text: I18n.tr("common.delete")
            onTriggered: chats.requestProjectDialog(
                root.kind === "project" ? "deleteProject" : "deleteSubproject",
                node.projectId, node.subprojectId)
        }
    }
}
