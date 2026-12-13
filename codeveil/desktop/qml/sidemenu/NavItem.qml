import QtQuick
import QtQuick.Controls
import "../theme"
import "../components"

// One entry of the side column: the icon sits in a fixed 40 px slot so it does
// not move between the rail and the expanded menu; the text shows when wide.
Rectangle {
    id: root
    property string iconName: "chat"
    property string text: ""
    property string tip: ""
    property bool accent: false
    property bool expanded: true
    signal clicked()

    implicitHeight: 38
    radius: Theme.radius
    color: accent ? (hover.hovered ? Theme.accentHover : Theme.accent)
                  : (hover.hovered ? Theme.sunken : "transparent")
    Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.hoverMs } }
    border.width: activeFocus ? 2 : 0
    border.color: Theme.focusRing
    activeFocusOnTab: true
    Keys.onReturnPressed: root.clicked()
    Keys.onEnterPressed: root.clicked()
    Keys.onSpacePressed: root.clicked()
    Accessible.onPressAction: root.clicked()

    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
    TapHandler { onTapped: root.clicked() }
    Accessible.role: Accessible.Button
    Accessible.name: root.text !== "" ? root.text : root.tip

    ToolTip.visible: (hover.hovered || root.activeFocus) && !root.expanded && root.tip !== ""
    ToolTip.text: root.tip
    ToolTip.delay: 400

    Icon {
        x: 12
        anchors.verticalCenter: parent.verticalCenter
        name: root.iconName
        size: 16
        color: root.accent ? Theme.textOnAccent : Theme.subtle
    }
    Text {
        x: 40
        width: Math.max(0, parent.width - 48)
        anchors.verticalCenter: parent.verticalCenter
        visible: root.expanded
        text: root.text
        elide: Text.ElideRight
        font.family: Theme.sans
        font.pixelSize: Theme.fontBody
        font.weight: root.accent ? Font.Medium : Font.Normal
        color: root.accent ? Theme.textOnAccent : Theme.text
    }
}
