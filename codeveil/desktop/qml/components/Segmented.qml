import QtQuick
import QtQuick.Layouts
import "../theme"

// Segmented control. `options` is a list of {value, label}.
Rectangle {
    id: root
    property var options: []
    property string current: ""
    signal picked(string value)

    implicitWidth: row.implicitWidth + 4
    implicitHeight: 32
    radius: Theme.radius
    color: Theme.panel
    border.color: Theme.border

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 2
        Repeater {
            model: root.options
            delegate: Rectangle {
                id: seg
                required property var modelData
                readonly property bool selected: modelData.value === root.current
                width: Math.max(86, lbl.implicitWidth + 28)
                height: root.height - 4
                radius: 4
                color: selected ? Theme.accentSoft : (ma.containsMouse ? Theme.sunken : "transparent")
                Behavior on color { ColorAnimation { duration: 90 } }
                Text {
                    id: lbl
                    anchors.centerIn: parent
                    text: seg.modelData.label
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontBody
                    font.weight: seg.selected ? Font.Medium : Font.Normal
                    color: seg.selected ? Theme.accent : Theme.text
                }
                MouseArea {
                    id: ma
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.picked(seg.modelData.value)
                }
            }
        }
    }
}
