import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../theme"
import "../../components"

// Name and goal of a chat (the open one or any chat of the list). Saved with chats.editChat.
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
    property bool loaded: false
    property string chatId: ""

    function show(id) {
        chatId = id
        error = null
        busy = false
        if (id === chats.current.chatId) {
            fill(chats.current)
        } else {
            loaded = false
            titleField.text = ""
            goalField.text = ""
            chats.loadDetails(id)
        }
        open()
        titleField.forceActiveFocus()
    }
    function fill(details) {
        titleField.text = details.isNew ? "" : (details.title || "")
        goalField.text = details.goal || ""
        loaded = true
    }
    function save() {
        if (!loaded) return
        busy = true
        error = null
        chats.editChat(chatId, titleField.text, goalField.text)
    }

    Connections {
        target: chats
        function onDetailsLoaded(details) { if (details.chatId === dlg.chatId && !dlg.loaded) dlg.fill(details) }
        function onActionDone(action) { if (action === "edit" && dlg.busy) { dlg.busy = false; dlg.close() } }
        function onActionFailed(action, err) { if (action === "edit" && dlg.opened && (dlg.busy || !dlg.loaded)) { dlg.busy = false; dlg.error = err } }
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
            AccentButton { text: I18n.tr("common.save"); enabled: dlg.loaded && !dlg.busy; onClicked: dlg.save() }
        }
    }
}
