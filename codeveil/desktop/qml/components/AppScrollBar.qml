import QtQuick
import QtQuick.Controls
import "../theme"

ScrollBar {
    id: root
    implicitWidth: 10
    minimumSize: 0.08
    policy: ScrollBar.AsNeeded

    contentItem: Rectangle {
        implicitWidth: 6
        implicitHeight: 6
        radius: 3
        color: Theme.subtle
        opacity: root.pressed ? 0.6 : (root.hovered ? 0.45 : (root.active ? 0.3 : 0))
        Behavior on opacity { NumberAnimation { easing.type: Theme.ease; duration: Theme.animMs } }
    }
    background: Item {}
}
