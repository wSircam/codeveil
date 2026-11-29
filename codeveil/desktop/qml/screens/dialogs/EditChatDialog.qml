import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../theme"
import "../../components"

// Name and goal of the open chat. Saved with chats.edit.
Popup {
    id: dlg
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    width: 420
    padding: 20
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    property var error: null
    property bool busy: false

    function show() {
        titleField.text = chats.current.isNew ? "" : (chats.current.title || "")
        goalField.text = chats.current.goal || ""
        error = null
        busy = false
        open()
        titleField.forceActiveFocus()
    }
    function save() {
        busy = true
        error = null
        chats.edit(titleField.text, goalField.text)
    }

    Connections {
        target: chats
        function onActionDone(action) { if (action === "edit" && dlg.busy) { dlg.busy = false; dlg.close() } }
        function onActionFailed(action, err) { if (action === "edit" && dlg.busy) { dlg.busy = false; dlg.error = err } }
    }

    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 120 } }
    Overlay.modal: Rectangle { color: "#66000000" }
    background: Rectangle {
        radius: Theme.radiusLarge
        color: Theme.panel
        border.color: Theme.border
    }

    contentItem: ColumnLayout {
        spacing: 10
        Text {
            text: I18n.tr("editDialog.title")
            font.family: Theme.sans
            font.pixelSize: 16
            font.weight: Font.DemiBold
            color: Theme.text
        }
        Text {
            text: I18n.tr("editDialog.name")
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }
        AppField {
            id: titleField
            Layout.fillWidth: true
            onAccepted: dlg.save()
        }
        Text {
            text: I18n.tr("editDialog.goal")
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }
        AppField {
            id: goalField
            Layout.fillWidth: true
            onAccepted: dlg.save()
        }
        ErrorText { Layout.fillWidth: true; error: dlg.error }
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 6
            spacing: 8
            Item { Layout.fillWidth: true }
            AccentButton { outlined: true; text: I18n.tr("common.cancel"); onClicked: dlg.close() }
            AccentButton { text: I18n.tr("common.save"); enabled: !dlg.busy; onClicked: dlg.save() }
        }
    }
}
