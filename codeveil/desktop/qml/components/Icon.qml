import QtQuick
import QtQuick.Shapes
import "Icons.js" as Icons
import "../theme"

// Vector icon drawn from an SVG path (see Icons.js).
Item {
    id: root
    property string name: "close"
    property color color: Theme.text
    property real size: 16
    readonly property var info: Icons.paths[name] || Icons.paths.close

    implicitWidth: size
    implicitHeight: size

    Shape {
        width: 24
        height: 24
        scale: root.size / 24
        transformOrigin: Item.TopLeft
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: root.color
            strokeWidth: root.info.w
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: root.info.d }
        }
    }
}
