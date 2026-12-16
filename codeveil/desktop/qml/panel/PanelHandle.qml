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

    // The panel's width as shown (the chosen one may not fit the window).
    readonly property real shownWidth: root.parent ? root.parent.width : appState.panelWidth

    function setWidth(value) {
        const win = root.Window.window ? root.Window.window.width : value * 2
        appState.panelWidth = review.clampPanelWidth(value, win, appState.sideMenuOpen ? 264 : 56)
    }

    Keys.onLeftPressed: (e) => setWidth(root.shownWidth + (e.modifiers & Qt.ShiftModifier ? 80 : 16))
    Keys.onRightPressed: (e) => setWidth(root.shownWidth - (e.modifiers & Qt.ShiftModifier ? 80 : 16))

    Rectangle {
        anchors.horizontalCenter: parent.horizontalCenter
        height: parent.height
        width: root.active ? 3 : 1
        color: root.active ? Theme.accent : Theme.border
        Behavior on width { NumberAnimation { easing.type: Theme.ease; duration: Theme.fastMs } }
    }
    MouseArea {
        id: dragArea
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.SizeHorCursor
        property real startX
        property int startWidth
        onPressed: (m) => { root.forceActiveFocus(); startX = mapToItem(null, m.x, 0).x; startWidth = root.shownWidth }
        onDoubleClicked: root.setWidth(appState.defaultPanelWidth)
        onPositionChanged: (m) => {
            if (!pressed) return
            root.setWidth(startWidth - (mapToItem(null, m.x, 0).x - startX))
        }
    }
}
