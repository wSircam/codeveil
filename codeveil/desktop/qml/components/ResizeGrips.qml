import QtQuick

// Drag areas on the edges and corners of a centered popup (put it in the
// popup's background): dragging asks for a new size through `resized`.
// The popup stays centered, so it grows on both sides: an edge moves with
// the pointer.
Item {
    id: root
    anchors.fill: parent
    property real minWidth: 420
    property real minHeight: 320
    property real maxWidth: 4000
    property real maxHeight: 4000
    property real grip: 6
    signal resized(real width, real height)

    // hx / hy: -1 left/top edge, 1 right/bottom edge, 0 not that axis.
    component Grip: MouseArea {
        id: area
        property int hx: 0
        property int hy: 0
        property point start
        property real startWidth: 0
        property real startHeight: 0
        hoverEnabled: true
        preventStealing: true
        cursorShape: hx !== 0 && hy !== 0 ? (hx === hy ? Qt.SizeFDiagCursor : Qt.SizeBDiagCursor)
                   : hx !== 0 ? Qt.SizeHorCursor : Qt.SizeVerCursor
        onPressed: (mouse) => {
            start = mapToGlobal(mouse.x, mouse.y)
            startWidth = root.width
            startHeight = root.height
        }
        onPositionChanged: (mouse) => {
            if (!pressed) return
            const now = mapToGlobal(mouse.x, mouse.y)
            const w = startWidth + 2 * hx * (now.x - start.x)
            const h = startHeight + 2 * hy * (now.y - start.y)
            root.resized(Math.max(root.minWidth, Math.min(root.maxWidth, w)),
                         Math.max(root.minHeight, Math.min(root.maxHeight, h)))
        }
    }

    Grip { objectName: "gripRight"; hx: 1; x: parent.width - root.grip; y: root.grip * 2
           width: root.grip; height: parent.height - root.grip * 4 }
    Grip { objectName: "gripLeft"; hx: -1; x: 0; y: root.grip * 2
           width: root.grip; height: parent.height - root.grip * 4 }
    Grip { objectName: "gripBottom"; hy: 1; x: root.grip * 2; y: parent.height - root.grip
           width: parent.width - root.grip * 4; height: root.grip }
    Grip { objectName: "gripTop"; hy: -1; x: root.grip * 2; y: 0
           width: parent.width - root.grip * 4; height: root.grip }
    Grip { objectName: "gripBottomRight"; hx: 1; hy: 1; x: parent.width - root.grip * 2
           y: parent.height - root.grip * 2; width: root.grip * 2; height: root.grip * 2 }
    Grip { hx: -1; hy: 1; x: 0; y: parent.height - root.grip * 2
           width: root.grip * 2; height: root.grip * 2 }
    Grip { hx: 1; hy: -1; x: parent.width - root.grip * 2; y: 0
           width: root.grip * 2; height: root.grip * 2 }
    Grip { hx: -1; hy: -1; x: 0; y: 0; width: root.grip * 2; height: root.grip * 2 }
}
