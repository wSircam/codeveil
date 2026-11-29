import QtQuick
import QtQuick.Layouts
import "../theme"

// Status line of a card: errors in red, confirmations in bold. An "ok"
// message clears itself after a few seconds.
Text {
    id: root
    property string kind: ""  // "", "error" or "ok"
    property bool autoClear: true  // an "ok" message clears itself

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
    visible: text !== ""
    wrapMode: Text.Wrap
    font.family: Theme.sans
    font.pixelSize: Theme.fontSmall
    font.weight: kind === "" ? Font.Normal : Font.DemiBold
    color: kind === "error" ? Theme.error : (kind === "ok" ? Theme.text : Theme.subtle)
    Accessible.role: Accessible.StaticText
    Accessible.name: text

    Timer {
        id: clearTimer
        interval: 2500
        onTriggered: root.text = ""
    }
}
