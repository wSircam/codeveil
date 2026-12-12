import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Asked when a save changes the type or baseURL of a provider that has a
// saved API key (settings.retargetAsked): Keep key, Clear key or Cancel.
// Nothing is saved until one of the first two is chosen; Cancel (also Esc)
// drops the change and the card keeps its edits.
Popup {
    id: dlg
    objectName: "retargetDialog"
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    width: 420
    padding: 20
    closePolicy: Popup.CloseOnEscape

    property int token: 0
    property var names: []

    function answer(choice) {
        const token = dlg.token
        dlg.token = 0
        close()
        if (token !== 0) settings.answerRetarget(token, choice)
    }

    Connections {
        target: settings
        function onRetargetAsked(token, names) {
            dlg.token = token
            dlg.names = names
            dlg.open()
            keepButton.forceActiveFocus()
        }
        function onRetargetDropped(token) {
            if (token === dlg.token) {
                dlg.token = 0
                dlg.close()
            }
        }
    }
    // Esc closes the popup without a choice: that is a Cancel.
    onClosed: if (token !== 0) answer("cancel")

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
            text: dlg.names.join(", ")
            visible: text !== ""
            elide: Text.ElideRight
            font.family: Theme.sans
            font.pixelSize: 16
            font.weight: Font.DemiBold
            color: Theme.text
        }
        Text {
            objectName: "retarget-text"
            Layout.fillWidth: true
            text: I18n.tr("settings.key.retargetConfirm")
            wrapMode: Text.WordWrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            color: Theme.text
            Accessible.role: Accessible.StaticText
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 6
            spacing: 8
            Item { Layout.fillWidth: true }
            AccentButton {
                objectName: "retarget-cancel"
                outlined: true
                text: I18n.tr("settings.key.retargetCancel")
                onClicked: dlg.answer("cancel")
            }
            DangerButton {
                objectName: "retarget-clear"
                text: I18n.tr("settings.key.retargetClear")
                onClicked: dlg.answer("clear")
            }
            AccentButton {
                id: keepButton
                objectName: "retarget-keep"
                text: I18n.tr("settings.key.retargetKeep")
                onClicked: dlg.answer("keep")
            }
        }
    }
}
