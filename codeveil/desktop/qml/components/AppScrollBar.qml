import QtQuick
import QtQuick.Controls
import "../theme"

// The app's vertical/horizontal scroll bar. While the content is longer than
// its view the thumb always stays visible (faint), so it is clear there is
// more and where in the content the view is; it gets stronger while
// scrolling, on hover and while dragged. Content that fits shows no bar.
// In a ScrollView set `view` to it: a custom bar there is not placed by the
// view, so it would sit at its top left with no height.
ScrollBar {
    id: root
    property Item view: null
    implicitWidth: 10
    implicitHeight: 10
    minimumSize: 0.08
    policy: ScrollBar.AsNeeded
    readonly property bool scrollable: root.size < 1.0

    contentItem: Rectangle {
        implicitWidth: 6
        implicitHeight: 6
        radius: 3
        color: Theme.subtle
        opacity: !root.scrollable ? 0
            : root.pressed ? 0.7 : (root.hovered ? 0.55 : (root.active ? 0.45 : 0.28))
        Behavior on opacity { NumberAnimation { easing.type: Theme.ease; duration: Theme.animMs } }
    }
    background: Item {}

    Binding { target: root; property: "parent"; value: root.view; when: root.view !== null }
    Binding {
        target: root; property: "x"; when: root.view !== null && root.orientation === Qt.Vertical
        value: root.view ? root.view.width - root.width : 0
    }
    Binding {
        target: root; property: "y"; when: root.view !== null && root.orientation === Qt.Vertical
        value: root.view ? root.view.topPadding : 0
    }
    Binding {
        target: root; property: "height"; when: root.view !== null && root.orientation === Qt.Vertical
        value: root.view ? root.view.availableHeight : 0
    }
}
