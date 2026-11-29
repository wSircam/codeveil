import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Right column: preview before sending and last send review. Width is set by
// the parent (appState.panelWidth). Placeholder content.
// Owned by the right panel work package.
Rectangle {
    id: root
    color: Theme.bg

    // Drag handle on the left edge.
    Item {
        id: handle
        width: 8
        height: parent.height
        z: 2
        Accessible.name: I18n.tr("panel.resize")
        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            height: parent.height
            width: dragArea.drag.active || dragArea.containsMouse ? 3 : 1
            color: dragArea.drag.active || dragArea.containsMouse ? Theme.accent : Theme.border
            Behavior on width { NumberAnimation { duration: 90 } }
        }
        MouseArea {
            id: dragArea
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.SizeHorCursor
            property real startX
            property int startWidth
            onPressed: (m) => { startX = mapToItem(null, m.x, 0).x; startWidth = appState.panelWidth }
            onPositionChanged: (m) => {
                if (!pressed) return
                appState.panelWidth = startWidth - (mapToItem(null, m.x, 0).x - startX)
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 16
        anchors.rightMargin: 14
        anchors.topMargin: 14
        spacing: 12

        Card {
            Layout.fillWidth: true
            Text {
                text: I18n.tr("panel.label")
                font.family: Theme.sans
                font.pixelSize: 14
                font.weight: Font.DemiBold
                color: Theme.text
            }
            Text {
                Layout.fillWidth: true
                text: I18n.tr("desktop.panel.empty")
                wrapMode: Text.Wrap
                font.family: Theme.sans
                font.pixelSize: Theme.fontBody
                color: Theme.subtle
            }
        }
        Item { Layout.fillHeight: true }
    }
}
