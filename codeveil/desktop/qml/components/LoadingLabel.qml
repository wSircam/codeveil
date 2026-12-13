import QtQuick
import QtQuick.Layouts
import "../theme"

// "Loading..." style line: the app spinner and a text, side by side.
RowLayout {
    id: root
    property alias text: label.text
    property int pixelSize: Theme.fontBody
    property color color: Theme.subtle
    property bool bold: false
    property bool wrap: false

    spacing: 8
    Spinner {
        Layout.alignment: Qt.AlignVCenter
        running: root.visible
        size: Math.round(root.pixelSize * 1.15)
    }
    Text {
        id: label
        Layout.fillWidth: root.wrap
        wrapMode: root.wrap ? Text.Wrap : Text.NoWrap
        font.family: Theme.sans
        font.pixelSize: root.pixelSize
        font.weight: root.bold ? Font.DemiBold : Font.Normal
        color: root.color
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
}
