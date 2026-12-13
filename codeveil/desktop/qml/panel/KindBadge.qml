import QtQuick
import QtQuick.Controls
import "../theme"

// Small letter badge with the kind of a new name, as code editors show it:
// C (class), f (function), p (property).
Rectangle {
    id: root
    property string kind: ""
    readonly property color tint: kind === "class" ? Theme.kindClass
                                  : kind === "function" ? Theme.kindFunction : Theme.kindProperty

    implicitWidth: 16
    implicitHeight: 16
    radius: 4
    color: Qt.rgba(tint.r, tint.g, tint.b, 0.18)
    border.width: 1
    border.color: Qt.rgba(tint.r, tint.g, tint.b, 0.55)
    Accessible.role: Accessible.StaticText
    Accessible.name: kind !== "" ? I18n.tr("names.kind." + kind) : ""

    Text {
        anchors.centerIn: parent
        text: root.kind === "class" ? "C" : root.kind === "function" ? "f" : "p"
        font.family: Theme.mono
        font.pixelSize: 10
        font.weight: Font.Bold
        color: root.tint
    }

    HoverHandler { id: hover }
    ToolTip.visible: hover.hovered && root.kind !== ""
    ToolTip.text: Accessible.name
    ToolTip.delay: 400
}
