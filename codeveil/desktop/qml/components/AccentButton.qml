import QtQuick
import QtQuick.Controls
import "../theme"

// Primary (accent filled) button; set outlined: true for the secondary look.
Button {
    id: root
    property bool outlined: false
    property string iconName: ""

    implicitHeight: 32
    implicitWidth: row.implicitWidth + 28
    hoverEnabled: true
    focusPolicy: Qt.TabFocus

    background: Rectangle {
        radius: Theme.radius
        color: root.outlined
               ? (root.down ? Theme.border : (root.hovered ? Theme.sunken : "transparent"))
               : (root.down || root.hovered ? Theme.accentHover : Theme.accent)
        border.width: root.outlined ? 1 : 0
        border.color: Theme.border
        opacity: root.enabled ? 1 : 0.5
        Behavior on color { ColorAnimation { duration: 90 } }
    }
    contentItem: Row {
        id: row
        spacing: 6
        anchors.centerIn: parent
        Icon {
            visible: root.iconName !== ""
            anchors.verticalCenter: parent.verticalCenter
            name: root.iconName
            size: 14
            color: root.outlined ? Theme.text : Theme.textOnAccent
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: root.text
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            font.weight: Font.Medium
            color: root.outlined ? Theme.text : Theme.textOnAccent
        }
    }
}
