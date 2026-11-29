import QtQuick
import "../theme"

// Drag handle on the left edge of the panel. Resizes appState.panelWidth
// (clamped by review.clampPanelWidth); arrow keys resize it when focused and
// a double click resets it to the default width.
Item {
    id: root
    width: 8
    activeFocusOnTab: true
    Accessible.role: Accessible.Slider
    Accessible.name: I18n.tr("panel.resize")

    readonly property bool active: dragArea.drag.active || dragArea.containsMouse || activeFocus

    readonly property int defaultWidth: 480

    function setWidth(value) {
        const win = root.Window.window ? root.Window.window.width : value * 2
        appState.panelWidth = review.clampPanelWidth(value, win)
    }

    Keys.onLeftPressed: (e) => setWidth(appState.panelWidth + (e.modifiers & Qt.ShiftModifier ? 80 : 16))
    Keys.onRightPressed: (e) => setWidth(appState.panelWidth - (e.modifiers & Qt.ShiftModifier ? 80 : 16))

    Rectangle {
        anchors.horizontalCenter: parent.horizontalCenter
        height: parent.height
        width: root.active ? 3 : 1
        color: root.active ? Theme.accent : Theme.border
        Behavior on width { NumberAnimation { duration: 90 } }
    }
    MouseArea {
        id: dragArea
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.SizeHorCursor
        property real startX
        property int startWidth
        onPressed: (m) => { root.forceActiveFocus(); startX = mapToItem(null, m.x, 0).x; startWidth = appState.panelWidth }
        onDoubleClicked: root.setWidth(root.defaultWidth)
        onPositionChanged: (m) => {
            if (!pressed) return
            root.setWidth(startWidth - (mapToItem(null, m.x, 0).x - startX))
        }
    }
}
