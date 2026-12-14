import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../theme"
import "../../components"

// Create, rename or delete a project or subproject (chats.projectDialogRequested).
// Deleting never deletes chats: the confirmation says how many move and where.
Popup {
    id: dlg
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    width: 400
    padding: 20
    closePolicy: Popup.CloseOnEscape

    // newProject, renameProject, deleteProject, newSubproject, renameSubproject, deleteSubproject
    property string mode: ""
    property string projectId: ""
    property string subprojectId: ""
    property var error: null
    property bool busy: false
    readonly property bool deleting: mode === "deleteProject" || mode === "deleteSubproject"
    readonly property bool onSubproject: mode.indexOf("Subproject") >= 0
    readonly property string targetName: chats.nameOf(onSubproject && mode !== "newSubproject" ? subprojectId : projectId)
    readonly property int moving: deleting ? chats.chatsToMove(projectId, mode === "deleteSubproject" ? subprojectId : "") : 0

    function show(m, project, subproject) {
        mode = m
        projectId = project
        subprojectId = subproject
        error = null
        busy = false
        nameField.text = (m === "renameProject" || m === "renameSubproject") ? targetName : ""
        open()
        if (!deleting) { nameField.forceActiveFocus(); nameField.selectAll() }
    }
    function save() {
        if (busy) return
        busy = true
        error = null
        const name = nameField.text
        if (mode === "newProject") chats.createProject(name)
        else if (mode === "renameProject") chats.renameProject(projectId, name)
        else if (mode === "deleteProject") chats.deleteProject(projectId)
        else if (mode === "newSubproject") chats.createSubproject(projectId, name)
        else if (mode === "renameSubproject") chats.renameSubproject(subprojectId, name)
        else if (mode === "deleteSubproject") chats.deleteSubproject(subprojectId)
    }

    Connections {
        target: chats
        function onActionDone(action) { if (action === "project" && dlg.busy) { dlg.busy = false; dlg.close() } }
        function onActionFailed(action, err) { if (action === "project" && dlg.busy) { dlg.busy = false; dlg.error = err } }
    }

    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; easing.type: Theme.ease; duration: Theme.animMs } }
    Overlay.modal: Rectangle { color: "#66000000" }
    background: Rectangle {
        radius: Theme.radiusLarge
        color: Theme.panel
        border.color: Theme.border
    }

    contentItem: ColumnLayout {
        spacing: 10
        Text {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            text: I18n.tr("projects.dialog." + dlg.mode, { name: dlg.targetName })
            textFormat: Text.PlainText
            font.family: Theme.sans
            font.pixelSize: 16
            font.weight: Font.DemiBold
            color: Theme.text
        }
        Text {
            visible: !dlg.deleting
            text: I18n.tr("editDialog.name")
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }
        AppField {
            id: nameField
            objectName: "projectNameField"
            visible: !dlg.deleting
            Layout.fillWidth: true
            maximumLength: 60
            Accessible.name: I18n.tr("editDialog.name")
            onAccepted: dlg.save()
        }
        Text {
            Layout.fillWidth: true
            visible: dlg.deleting
            wrapMode: Text.WordWrap
            text: dlg.moving === 0 ? I18n.tr("projects.deleteEmpty")
                  : I18n.tr(dlg.mode === "deleteSubproject" ? "projects.deleteMovesUp" : "projects.deleteMovesOut",
                            { count: dlg.moving, name: chats.nameOf(dlg.projectId) })
            textFormat: Text.PlainText
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            color: Theme.text
        }
        ErrorText { Layout.fillWidth: true; error: dlg.error }
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 6
            spacing: 8
            Item { Layout.fillWidth: true }
            AccentButton { outlined: true; text: I18n.tr("common.cancel"); onClicked: dlg.close() }
            AccentButton {
                visible: !dlg.deleting
                text: I18n.tr(dlg.mode.indexOf("new") === 0 ? "projects.create" : "common.save")
                enabled: !dlg.busy && nameField.text.trim() !== ""
                onClicked: dlg.save()
            }
            Button {
                id: deleteButton
                visible: dlg.deleting
                implicitHeight: 32
                implicitWidth: delLabel.implicitWidth + 28
                enabled: !dlg.busy
                hoverEnabled: true
                background: Rectangle {
                    radius: Theme.radius
                    color: Theme.error
                    opacity: deleteButton.enabled ? (deleteButton.hovered ? 0.85 : 1) : 0.5
                }
                contentItem: Text {
                    id: delLabel
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    text: I18n.tr("common.delete")
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontBody
                    font.weight: Font.Medium
                    color: Theme.textOnAccent
                }
                onClicked: dlg.save()
            }
        }
    }
}
