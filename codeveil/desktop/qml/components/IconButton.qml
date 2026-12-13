import QtQuick
import QtQuick.Controls
import "../theme"

AbstractButton {
    id: root
    property string iconName: "close"
    property string tip: ""
    property real iconSize: 16
    property bool active: false
    // Round with a subtle border (composer toolbar), 34 px like the send button.
    property bool round: false

    implicitWidth: round ? 34 : 30
    implicitHeight: round ? 34 : 30
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    Accessible.name: tip

    background: Rectangle {
        radius: root.round ? width / 2 : Theme.radius
        color: root.down ? Theme.border : (root.hovered || root.active ? Theme.sunken : "transparent")
        border.width: root.visualFocus ? 2 : (root.round ? 1 : 0)
        border.color: root.visualFocus ? Theme.focusRing : Theme.border
        Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.hoverMs } }
    }
    contentItem: Item {
        Icon {
            anchors.centerIn: parent
            name: root.iconName
            size: root.iconSize
            color: root.hovered || root.active ? Theme.text : Theme.subtle
        }
    }

    // A click hides the tooltip until the pointer leaves: the content may
    // move under it (a sliding list), and the tooltip must not follow.
    property bool tipSuppressed: false
    onPressed: tipSuppressed = true
    onHoveredChanged: if (!hovered) tipSuppressed = false

    ToolTip.visible: hovered && tip !== "" && !tipSuppressed
    ToolTip.text: tip
    ToolTip.delay: 500
}
