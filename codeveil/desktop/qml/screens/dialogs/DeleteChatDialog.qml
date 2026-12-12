import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../theme"
import "../../components"

// Confirmation before deleting a chat (chats.deleteChatById).
Popup {
    id: dlg
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    width: 400
    padding: 20
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    property string message: ""
    property string chatId: ""
    property var error: null
    property bool busy: false

    // The name is the chat title, or the translated "untitled" (a nested message).
    function show(id, title) {
        chatId = id
        const msg = chats.deleteTextFor(title || "")
        const params = {}
        for (const name in msg.params) {
            const value = msg.params[name]
            const text = (value !== null && typeof value === "object" && value.key)
                ? I18n.tr(value.key, value.params) : value
            // The name is user input: escaped, then shown in bold as rich text.
            params[name] = "<b>" + chats.htmlEscape(String(text)) + "</b>"
        }
        message = I18n.tr(msg.key, params)
        error = null
        busy = false
        open()
    }

    Connections {
        target: chats
        function onActionDone(action) { if (action === "delete" && dlg.busy) { dlg.busy = false; dlg.close() } }
        function onActionFailed(action, err) { if (action === "delete" && dlg.busy) { dlg.busy = false; dlg.error = err } }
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
            text: I18n.tr("deleteDialog.title")
            font.family: Theme.sans
            font.pixelSize: 16
            font.weight: Font.DemiBold
            color: Theme.text
        }
        Text {
            Layout.fillWidth: true
            text: dlg.message
            textFormat: Text.RichText
            wrapMode: Text.WordWrap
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
            Button {
                id: deleteButton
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
                onClicked: { dlg.busy = true; dlg.error = null; chats.deleteChatById(dlg.chatId) }
            }
        }
    }
}
