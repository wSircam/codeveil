import QtQuick
import "../theme"

Rectangle {
    id: root
    property alias text: label.text

    implicitWidth: label.implicitWidth + 12
    implicitHeight: 18
    radius: 4
    color: Theme.accentSoft

    Text {
        id: label
        anchors.centerIn: parent
        font.family: Theme.sans
        font.pixelSize: 11
        font.weight: Font.Medium
        color: Theme.accent
    }
}
