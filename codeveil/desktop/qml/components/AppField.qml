import QtQuick
import QtQuick.Controls
import "../theme"

TextField {
    id: root
    property bool mono: false

    implicitHeight: 32
    leftPadding: 10
    rightPadding: 10
    color: Theme.text
    selectionColor: Theme.accent
    selectedTextColor: Theme.textOnAccent
    placeholderTextColor: Theme.placeholder
    font.family: mono ? Theme.mono : Theme.sans
    font.pixelSize: Theme.fontBody
    selectByMouse: true
    verticalAlignment: TextInput.AlignVCenter

    background: Rectangle {
        radius: Theme.radius
        color: Theme.panel
        border.width: root.activeFocus ? 2 : 1
        border.color: root.activeFocus ? Theme.accent : (root.hovered ? Theme.subtle : Theme.borderStrong)
    }
}
