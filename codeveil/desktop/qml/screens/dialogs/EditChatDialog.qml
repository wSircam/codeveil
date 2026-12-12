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
    closePolicy: Popup.CloseOnEscape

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
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 3 * 18 + 16
            radius: Theme.radius
            color: Theme.panel
            border.width: goalField.activeFocus ? 2 : 1
            border.color: goalField.activeFocus ? Theme.accent : Theme.borderStrong

            Flickable {
                id: goalFlick
                anchors.fill: parent
                anchors.margins: 1
                contentWidth: width
                contentHeight: goalField.implicitHeight
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: AppScrollBar {}

                // Wraps; Enter inserts a new line, Ctrl+Enter saves.
                TextArea {
                    id: goalField
                    width: goalFlick.width
                    wrapMode: TextArea.Wrap
                    topPadding: 7
                    bottomPadding: 7
                    leftPadding: 10
                    rightPadding: 10
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontBody
                    color: Theme.text
                    selectionColor: Theme.accent
                    selectedTextColor: Theme.textOnAccent
                    selectByMouse: true
                    background: null
                    Accessible.name: I18n.tr("editDialog.goal")
                    Keys.onPressed: (event) => {
                        if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter)
                                && (event.modifiers & Qt.ControlModifier)) {
                            dlg.save()
                            event.accepted = true
                        }
                    }
                    onCursorRectangleChanged: {
                        const r = cursorRectangle
                        if (r.y < goalFlick.contentY) goalFlick.contentY = r.y
                        else if (r.y + r.height > goalFlick.contentY + goalFlick.height)
                            goalFlick.contentY = r.y + r.height - goalFlick.height
                    }
                }
            }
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
