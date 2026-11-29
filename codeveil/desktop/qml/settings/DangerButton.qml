import QtQuick
import QtQuick.Controls
import "../theme"
import "../components"

// Outlined button for destructive confirmations.
Button {
    id: root
    implicitHeight: 32
    implicitWidth: label.implicitWidth + 28
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus

    background: Rectangle {
        radius: Theme.radius
        color: root.down ? Theme.border : (root.hovered ? Theme.sunken : "transparent")
        border.width: root.activeFocus ? 2 : 1
        border.color: Theme.error
        opacity: root.enabled ? 1 : 0.5
    }
    contentItem: Text {
        id: label
        text: root.text
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        font.family: Theme.sans
        font.pixelSize: Theme.fontBody
        font.weight: Font.Medium
        color: Theme.error
    }
    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()
}
