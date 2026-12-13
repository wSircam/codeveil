import QtQuick
import QtQuick.Layouts
import "../theme"

// Segmented control. `options` is a list of {value, label} (an option with
// enabled: false is shown but skipped by the arrow keys). One tab stop;
// Left/Right (Up/Down) move the selection like a radio group.
Rectangle {
    id: root
    property var options: []
    property string current: ""
    signal picked(string value)

    activeFocusOnTab: true
    Accessible.role: Accessible.Grouping

    function step(delta) {
        let at = -1
        for (let i = 0; i < options.length; i++) {
            if (options[i].value === current) at = i
        }
        for (let i = at + delta; i >= 0 && i < options.length; i += delta) {
            if (options[i].enabled !== false) { picked(options[i].value); return }
        }
    }
    Keys.onPressed: (event) => {
        if (event.key === Qt.Key_Left || event.key === Qt.Key_Up) { step(-1); event.accepted = true }
        else if (event.key === Qt.Key_Right || event.key === Qt.Key_Down) { step(1); event.accepted = true }
    }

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
                border.width: selected && root.activeFocus ? 2 : 0
                border.color: Theme.focusRing
                Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.hoverMs } }
                Accessible.role: Accessible.RadioButton
                Accessible.name: seg.modelData.label
                Accessible.checkable: true
                Accessible.checked: seg.selected
                Accessible.onPressAction: root.picked(seg.modelData.value)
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
