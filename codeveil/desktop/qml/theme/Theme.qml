pragma Singleton
import QtQuick

// Color tokens (light / dark). `appState.dark` is computed in Python from the
// theme mode and the OS color scheme.
QtObject {
    readonly property bool dark: appState.dark

    readonly property color bg: dark ? "#1c1b18" : "#f4f1ec"
    readonly property color panel: dark ? "#262521" : "#ffffff"
    readonly property color sunken: dark ? "#2e2d29" : "#ece8e1"
    readonly property color text: dark ? "#e2e0da" : "#26241e"
    readonly property color subtle: dark ? "#aeaa9f" : "#5f5a50"
    // Hint text of empty fields: clearly dimmer than typed text and than `subtle`.
    readonly property color placeholder: dark ? "#77746b" : "#8c8678"
    readonly property color border: dark ? "#3a3833" : "#d8d2c6"
    readonly property color accent: dark ? "#d97757" : "#b8552f"
    readonly property color accentHover: dark ? "#e68d70" : "#9c4524"
    readonly property color accentSoft: dark ? "#4a3328" : "#f3e2d8"
    readonly property color textOnAccent: dark ? "#1c1b18" : "#fffaf5"
    readonly property color error: dark ? "#e5857a" : "#a83232"
    // Background of a leaked value highlighted in the send preview.
    readonly property color leakBg: dark ? "#6b2c25" : "#f5cdc4"
    readonly property color bubble: dark ? "#33312c" : "#e6e0d4"

    readonly property int radius: 6
    readonly property int radiusLarge: 14
    readonly property int fontBody: 13
    readonly property int fontSmall: 12
    // Animation lengths: 0 when the OS asks for reduced motion (timeline.animations is false).
    readonly property bool motion: timeline.animations
    readonly property int animMs: motion ? 160 : 0
    readonly property int fastMs: motion ? 90 : 0
    readonly property int slowMs: motion ? 400 : 0
    // Panels and lists that slide: a bit longer so the easing reads.
    readonly property int slideMs: motion ? 220 : 0
    // Easing curves: things that appear or move in decelerate (OutCubic),
    // things that leave accelerate (InCubic), loops breathe (InOutSine).
    // Never linear.
    readonly property int ease: Easing.OutCubic
    readonly property int easeExit: Easing.InCubic
    readonly property int easeLoop: Easing.InOutSine
    // Keyboard focus ring.
    readonly property color focusRing: dark ? "#7cb7ff" : "#1a5fb4"

    readonly property string sans: Qt.platform.os === "windows" ? "Segoe UI" : "Sans Serif"
    readonly property string mono: Qt.platform.os === "windows" ? "Consolas" : "Monospace"
}
