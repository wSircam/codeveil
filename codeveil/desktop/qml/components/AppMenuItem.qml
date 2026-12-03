import QtQuick
import QtQuick.Controls
import "../theme"

MenuItem {
    id: root
    property string hint: ""
    property bool checkedMark: false

    implicitWidth: Math.max(190, label.implicitWidth + hintText.implicitWidth + 64)
    implicitHeight: 30
    hoverEnabled: true
    padding: 0

    background: Rectangle {
        anchors.fill: parent
        anchors.margins: 2
        radius: 4
        color: root.highlighted || root.hovered ? Theme.sunken : "transparent"
        opacity: root.enabled ? 1 : 0.5
    }
    contentItem: Item {
        Icon {
            x: 10
            anchors.verticalCenter: parent.verticalCenter
            name: "check"
            size: 12
            color: Theme.accent
            visible: root.checkedMark
        }
        Text {
            id: label
            x: 30
            anchors.verticalCenter: parent.verticalCenter
            text: root.text
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            color: Theme.text
        }
        Text {
            id: hintText
            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            text: root.hint
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }
    }
    arrow: Icon {
        x: root.width - width - 10
        y: (root.height - height) / 2
        visible: root.subMenu
        name: "chevronRight"
        size: 12
        color: Theme.subtle
    }
}
