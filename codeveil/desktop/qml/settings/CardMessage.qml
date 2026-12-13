import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// Status line of a card: errors in red, confirmations in bold. An "ok"
// message clears itself after a few seconds.
Text {
    id: root
    property string kind: ""  // "", "busy" (with the spinner), "error" or "ok"
    property bool autoClear: true  // an "ok" message clears itself
    // Keep one line of space even when empty, so the card does not grow
    // when a message appears (the test connection result).
    property bool reserveSpace: false

    function notify(message, kind) {
        root.kind = kind || ""
        root.text = message
        if (root.kind === "ok" && root.autoClear)
            clearTimer.restart()
        else
            clearTimer.stop()
    }
    function clear() { notify("", "") }

    Layout.fillWidth: true
    leftPadding: kind === "busy" ? spinner.width + 8 : 0
    visible: text !== "" || reserveSpace
    Layout.minimumHeight: reserveSpace ? lineMetrics.height : 0
    wrapMode: Text.Wrap
    font.family: Theme.sans
    font.pixelSize: Theme.fontSmall
    font.weight: kind === "" || kind === "busy" ? Font.Normal : Font.DemiBold
    color: kind === "error" ? Theme.error : (kind === "ok" ? Theme.text : Theme.subtle)
    Accessible.role: Accessible.StaticText
    Accessible.name: text

    Spinner {
        id: spinner
        y: (lineMetrics.height - height) / 2
        size: 14
        running: root.kind === "busy" && root.text !== ""
    }

    FontMetrics {
        id: lineMetrics
        font: root.font
    }

    Timer {
        id: clearTimer
        interval: 2500
        onTriggered: root.text = ""
    }
}
