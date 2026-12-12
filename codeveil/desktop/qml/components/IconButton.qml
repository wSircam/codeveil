import QtQuick
import QtQuick.Controls
import "../theme"

AbstractButton {
    id: root
    property string iconName: "close"
    property string tip: ""
    property real iconSize: 16
    property bool active: false

    implicitWidth: 30
    implicitHeight: 30
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    Accessible.name: tip

    background: Rectangle {
        radius: Theme.radius
        color: root.down ? Theme.border : (root.hovered || root.active ? Theme.sunken : "transparent")
        border.width: root.visualFocus ? 2 : 0
        border.color: Theme.focusRing
        Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.fastMs } }
    }
    contentItem: Item {
        Icon {
            anchors.centerIn: parent
            name: root.iconName
            size: root.iconSize
            color: root.hovered || root.active ? Theme.text : Theme.subtle
        }
    }

    ToolTip.visible: hovered && tip !== ""
    ToolTip.text: tip
    ToolTip.delay: 500
}
