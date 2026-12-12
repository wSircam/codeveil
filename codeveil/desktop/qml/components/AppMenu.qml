import QtQuick
import QtQuick.Controls
import "../theme"

Menu {
    id: root
    padding: 4
    delegate: AppMenuItem {}
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; easing.type: Theme.ease; duration: Theme.animMs } }

    background: Rectangle {
        implicitWidth: 190
        radius: 8
        color: Theme.panel
        border.color: Theme.border
    }
}
