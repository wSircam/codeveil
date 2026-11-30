import QtQuick
import QtQuick.Shapes
import "../theme"

// Vector icon drawn from an SVG path (see theme/Icons.qml).
Item {
    id: root
    property string name: "close"
    property color color: Theme.text
    property real size: 16
    readonly property var info: Icons.paths[name] || Icons.paths.close

    implicitWidth: size
    implicitHeight: size

    // The software scene graph (QT_QUICK_BACKEND=software, and the offscreen
    // platform the screenshot tool uses) draws a Shape as a render node, and
    // a render node that lies completely outside an ancestor's clip (a code
    // block scrolled out of the timeline) gets an empty clip region, which
    // the Shape treats as "no clip": the icon is painted unclipped over the
    // top bar. Drawing the icon into a layer turns it into an ordinary image
    // node, which that renderer clips correctly. GPU backends do not need it.
    layer.enabled: GraphicsInfo.api === GraphicsInfo.Software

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
