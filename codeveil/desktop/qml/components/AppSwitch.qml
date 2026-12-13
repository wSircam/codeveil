import QtQuick
import QtQuick.Controls
import "../theme"

Switch {
    id: root
    implicitWidth: 38
    implicitHeight: 22
    hoverEnabled: true

    indicator: Rectangle {
        width: 38
        height: 22
        radius: 11
        color: root.checked ? Theme.accent : Theme.sunken
        border.color: root.checked ? Theme.accent : Theme.borderStrong
        opacity: root.enabled ? 1 : 0.5
        Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.stateMs } }

        Rectangle {
            x: root.checked ? parent.width - width - 3 : 3
            anchors.verticalCenter: parent.verticalCenter
            width: 16
            height: 16
            radius: 8
            color: root.checked ? Theme.textOnAccent : Theme.subtle
            Behavior on x { NumberAnimation { duration: Theme.animMs; easing.type: Theme.ease } }
        }
    }
    contentItem: Item {}
}
