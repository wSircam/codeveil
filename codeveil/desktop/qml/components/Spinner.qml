import QtQuick
import QtQuick.Shapes
import "../theme"

// The one loading indicator of the app: an accent arc that spins and
// breathes (its length grows and shrinks) while `running`. Hidden when
// stopped. With reduced motion it stays still as a short arc.
Item {
    id: root
    property bool running: true
    property int size: 16
    property color color: Theme.accent
    property real lineWidth: Math.max(2, size / 8)

    implicitWidth: size
    implicitHeight: size
    visible: running
    Accessible.role: Accessible.Animation
    Accessible.ignored: true

    // Faint full ring under the arc.
    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: Qt.alpha(root.color, 0.2)
            strokeWidth: root.lineWidth
            fillColor: "transparent"
            PathAngleArc {
                centerX: root.size / 2
                centerY: root.size / 2
                radiusX: (root.size - root.lineWidth) / 2
                radiusY: radiusX
                startAngle: 0
                sweepAngle: 360
            }
        }
    }

    Shape {
        id: arc
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        property real sweep: 90
        ShapePath {
            strokeColor: root.color
            strokeWidth: root.lineWidth
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            PathAngleArc {
                centerX: root.size / 2
                centerY: root.size / 2
                radiusX: (root.size - root.lineWidth) / 2
                radiusY: radiusX
                startAngle: -90
                sweepAngle: arc.sweep
            }
        }

        RotationAnimator on rotation {
            running: root.running && root.visible && Theme.motion
            loops: Animation.Infinite
            from: 0
            to: 360
            duration: 900
            easing.type: Theme.easeLoop
        }
        SequentialAnimation on sweep {
            running: root.running && root.visible && Theme.motion
            loops: Animation.Infinite
            NumberAnimation { from: 60; to: 250; duration: 700; easing.type: Theme.easeLoop }
            NumberAnimation { from: 250; to: 60; duration: 700; easing.type: Theme.easeLoop }
        }
    }
}
