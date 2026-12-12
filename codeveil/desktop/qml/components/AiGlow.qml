import QtQuick
import "../theme"

// AI glow: an animated neon gradient border drawn around a control when the
// app set its value for the user (an auto-detected variant). It spins for
// about 2 s and fades out. Cheap: a small Canvas repainted while it runs, no
// shader. Under reduced motion (Theme.motion false) it never shows; the
// caller's "auto" tag carries the information alone. It never takes input.
//
// Usage: place it over the control (anchors.fill + negative margins) and call
// play(); stop() hides it at once (the user touched the control).
Canvas {
    id: root
    property real radius: Theme.radius + 2
    property real lineWidth: 2
    property real angle: 0
    readonly property bool running: anim.running
    // Neon rainbow; the first color repeats at the end so the ring has no seam.
    readonly property var colors: ["#ff3cac", "#a855f7", "#3b82f6", "#22d3ee",
                                   "#a3e635", "#facc15", "#fb923c", "#ff3cac"]

    opacity: 0
    visible: opacity > 0
    enabled: false
    Accessible.ignored: true

    function play() {
        if (!Theme.motion) {
            root.stop()
            return
        }
        anim.restart()
    }

    function stop() {
        anim.stop()
        root.opacity = 0
    }

    onAngleChanged: if (visible) requestPaint()
    onVisibleChanged: if (visible) requestPaint()
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()

    function ring(ctx, inset) {
        const r = Math.max(0, Math.min(root.radius, (root.height - 2 * inset) / 2))
        const x = inset, y = inset
        const w = root.width - 2 * inset, h = root.height - 2 * inset
        ctx.beginPath()
        ctx.moveTo(x + r, y)
        ctx.lineTo(x + w - r, y)
        ctx.arcTo(x + w, y, x + w, y + r, r)
        ctx.lineTo(x + w, y + h - r)
        ctx.arcTo(x + w, y + h, x + w - r, y + h, r)
        ctx.lineTo(x + r, y + h)
        ctx.arcTo(x, y + h, x, y + h - r, r)
        ctx.lineTo(x, y + r)
        ctx.arcTo(x, y, x + r, y, r)
        ctx.closePath()
    }

    onPaint: {
        const ctx = getContext("2d")
        ctx.reset()
        if (root.width <= 0 || root.height <= 0)
            return
        const gradient = ctx.createConicalGradient(root.width / 2, root.height / 2, root.angle)
        for (let i = 0; i < root.colors.length; i++)
            gradient.addColorStop(i / (root.colors.length - 1), root.colors[i])
        ctx.strokeStyle = gradient
        // A soft wide stroke under a crisp one gives the neon halo.
        ctx.globalAlpha = 0.35
        ctx.lineWidth = root.lineWidth * 3
        root.ring(ctx, root.lineWidth * 1.5)
        ctx.stroke()
        ctx.globalAlpha = 1
        ctx.lineWidth = root.lineWidth
        root.ring(ctx, root.lineWidth * 1.5)
        ctx.stroke()
    }

    ParallelAnimation {
        id: anim
        NumberAnimation {
            target: root
            property: "angle"
            from: 0
            to: 4 * Math.PI
            duration: 2600
            easing.type: Theme.easeLoop
        }
        SequentialAnimation {
            NumberAnimation { target: root; property: "opacity"; from: 0; to: 1; easing.type: Theme.ease; duration: 200 }
            PauseAnimation { duration: 1800 }
            NumberAnimation { target: root; property: "opacity"; to: 0; duration: 600; easing.type: Easing.InQuad }
        }
    }
}
