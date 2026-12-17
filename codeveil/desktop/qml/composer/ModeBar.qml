import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Editing a sent message, or the first message of a fork: what the
// send will do, and Cancel.
Rectangle {
    id: modeBar
    objectName: "composerModeBar"
    readonly property bool editing: composer.editingTurn > 0
    readonly property bool forking: composer.forkTitle !== ""
    Layout.fillWidth: true
    Layout.preferredHeight: (editing || forking) ? modeRow.implicitHeight + 14 : 0
    visible: Layout.preferredHeight > 0
    opacity: (editing || forking) ? 1 : 0
    clip: true
    radius: Theme.radius
    color: Theme.accentSoft
    Behavior on Layout.preferredHeight { NumberAnimation { duration: Theme.animMs; easing.type: Theme.ease } }
    Behavior on opacity { NumberAnimation { duration: Theme.animMs; easing.type: Theme.ease } }
    RowLayout {
        id: modeRow
        x: 12
        y: 7
        width: parent.width - 24
        spacing: 8
        Icon {
            name: modeBar.forking ? "chat" : "back"
            size: 14
            color: Theme.accent
        }
        Text {
            Layout.fillWidth: true
            text: modeBar.editing
                  ? I18n.tr("compose.editingMessage", { number: composer.editingNumber })
                  : I18n.tr("compose.forking", { title: composer.forkTitle })
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.text
        }
        AccentButton {
            objectName: "composerModeCancel"
            outlined: true
            implicitHeight: 26
            text: I18n.tr("common.cancel")
            onClicked: modeBar.editing ? composer.cancelEdit() : composer.cancelFork()
        }
    }
}
