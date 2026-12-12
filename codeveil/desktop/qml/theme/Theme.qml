pragma Singleton
import QtQuick

// Color tokens (light / dark). `appState.dark` is computed in Python from the
// theme mode and the OS color scheme.
QtObject {
    readonly property bool dark: appState.dark

    readonly property color bg: dark ? "#1a1917" : "#f4f1ec"
    readonly property color panel: dark ? "#262520" : "#ffffff"
    readonly property color sunken: dark ? "#302e29" : "#ebe6de"
    // Cards that sit on the page (Settings, Context panel): one step above
    // `panel` so they read as separate surfaces.
    readonly property color raised: dark ? "#312f2a" : "#ffffff"
    readonly property color text: dark ? "#eeebe4" : "#211f1a"
    readonly property color subtle: dark ? "#c0bbaf" : "#55504a"
    // Hint text of empty fields: clearly dimmer than typed text and than `subtle`.
    readonly property color placeholder: dark ? "#928e83" : "#78726a"
    // Dividers and card edges (decorative).
    readonly property color border: dark ? "#4a4740" : "#d2cbbe"
    // Edges of controls you type in or toggle: at least 3:1 against the surfaces (WCAG 1.4.11).
    readonly property color borderStrong: dark ? "#757064" : "#8e877a"
    readonly property color accent: dark ? "#e2825f" : "#a54a26"
    readonly property color accentHover: dark ? "#eb9a7c" : "#8c3d1e"
    readonly property color accentSoft: dark ? "#4d3428" : "#f5e3d9"
    readonly property color textOnAccent: dark ? "#1a1917" : "#fffaf5"
    readonly property color error: dark ? "#f08f84" : "#a12e2e"
    // Background of a leaked value highlighted in the send preview.
    readonly property color leakBg: dark ? "#6b2c25" : "#f5cdc4"
    readonly property color bubble: dark ? "#383630" : "#e4ddd0"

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
    readonly property color focusRing: dark ? "#86bdff" : "#1a5fb4"

    readonly property string sans: Qt.platform.os === "windows" ? "Segoe UI" : "Sans Serif"
    readonly property string mono: Qt.platform.os === "windows" ? "Consolas" : "Monospace"
}
