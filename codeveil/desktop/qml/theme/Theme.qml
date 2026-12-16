pragma Singleton
import QtQuick

// Color tokens (light / dark). `appState.dark` is computed in Python from the
// theme mode and the OS color scheme.
QtObject {
    readonly property bool dark: appState.dark

    property color bg: dark ? "#1a1917" : "#f4f1ec"
    property color panel: dark ? "#262520" : "#ffffff"
    property color sunken: dark ? "#302e29" : "#ebe6de"
    // Cards that sit on the page (Settings, Context panel): one step above
    // `panel` so they read as separate surfaces.
    property color raised: dark ? "#312f2a" : "#ffffff"
    // Hover of a row on a raised card (Files and Review lists): sunken is
    // nearly the card's own color in dark mode, so it would not show.
    property color cardHover: dark ? "#403d36" : "#ebe6de"
    property color text: dark ? "#eeebe4" : "#211f1a"
    property color subtle: dark ? "#c0bbaf" : "#55504a"
    // Hint text of empty fields: clearly dimmer than typed text and than `subtle`.
    property color placeholder: dark ? "#928e83" : "#78726a"
    // Dividers and card edges (decorative).
    property color border: dark ? "#4a4740" : "#d2cbbe"
    // Edges of controls you type in or toggle: at least 3:1 against the surfaces (WCAG 1.4.11).
    property color borderStrong: dark ? "#757064" : "#8e877a"
    property color accent: dark ? "#e2825f" : "#a54a26"
    property color accentHover: dark ? "#eb9a7c" : "#8c3d1e"
    property color accentSoft: dark ? "#4d3428" : "#f5e3d9"
    property color textOnAccent: dark ? "#1a1917" : "#fffaf5"
    property color error: dark ? "#f08f84" : "#a12e2e"
    // Background of a leaked value highlighted in the send preview.
    property color leakBg: dark ? "#6b2c25" : "#f5cdc4"
    property color bubble: dark ? "#383630" : "#e4ddd0"
    // Names of sent files in the answers' prose.
    property color pathTint: dark ? "#8ec5e8" : "#1f5f8b"
    // Kind badges of the new names (class, function, property).
    property color kindClass: dark ? "#e0b860" : "#8a5a00"
    property color kindFunction: dark ? "#b9a3e3" : "#6a3fa0"
    property color kindProperty: dark ? "#82c7a5" : "#2d7a55"

    readonly property int radius: 6
    readonly property int radiusLarge: 14
    readonly property int fontBody: 13
    readonly property int fontSmall: 12
    // Animation lengths: 0 when the OS asks for reduced motion (timeline.animations is false).
    readonly property bool motion: timeline.animations
    readonly property int animMs: motion ? 160 : 0
    readonly property int fastMs: motion ? 90 : 0
    readonly property int slowMs: motion ? 400 : 0
    // Light/dark switch: long enough to read as a fade.
    readonly property int themeMs: motion ? 350 : 0
    // Panels and lists that slide: a bit longer so the easing reads.
    readonly property int slideMs: motion ? 220 : 0
    // Easing curves: things that appear or move in decelerate (OutCubic),
    // things that leave accelerate (InCubic), loops breathe (InOutSine).
    // Never linear.
    readonly property int ease: Easing.OutCubic
    readonly property int easeExit: Easing.InCubic
    readonly property int easeLoop: Easing.InOutSine
    // While light/dark fades, the Theme colors animate on their own: the
    // hover and press animations of the controls step aside (duration 0) so
    // they follow the fade frame by frame instead of trailing it and jumping
    // at the end. Use `hoverMs` for every color Behavior outside this file.
    property bool switching: false
    onDarkChanged: { switching = true; switchEnd.restart() }
    property Timer switchEnd: Timer {
        interval: themeMs + 60
        onTriggered: switching = false
    }
    readonly property int hoverMs: switching ? 0 : fastMs
    readonly property int stateMs: switching ? 0 : animMs
    // Keyboard focus ring.
    property color focusRing: dark ? "#86bdff" : "#1a5fb4"

    // Switching between light and dark fades the colors instead of jumping.
    Behavior on bg { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on panel { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on sunken { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on raised { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on cardHover { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on text { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on subtle { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on placeholder { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on border { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on borderStrong { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on accent { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on accentHover { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on accentSoft { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on textOnAccent { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on error { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on leakBg { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on bubble { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on kindClass { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on kindFunction { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on kindProperty { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on pathTint { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }
    Behavior on focusRing { ColorAnimation { duration: themeMs; easing.type: Easing.InOutCubic } }

    readonly property string sans: Qt.platform.os === "windows" ? "Segoe UI" : "Sans Serif"
    readonly property string mono: Qt.platform.os === "windows" ? "Consolas" : "Monospace"

    // Syntax colors of code (CodeHighlighter kinds) for the current theme.
    // Fixed values per theme, not animated colors, which are still fading
    // when the theme flips. `leak` marks an original name in sent code.
    function codeColors() {
        return {
            keyword: dark ? "#d79be0" : "#8a3b9a",
            string: dark ? "#a8cf8e" : "#3d7a1f",
            comment: dark ? "#8f8a7f" : "#7a746a",
            number: dark ? "#e9a46b" : "#a2530c",
            type: dark ? "#e6c47a" : "#7c5800",
            function: dark ? "#86b8f0" : "#1f5fa8",
            annotation: dark ? "#d3a07c" : "#94512a",
            "new": dark ? "#f08f84" : "#a12e2e",
            leak: dark ? "#6b2c25" : "#f5cdc4"
        }
    }
}
