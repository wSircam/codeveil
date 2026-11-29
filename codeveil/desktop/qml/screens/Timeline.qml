import QtQuick
import "../theme"
import "../components"

// Conversation area. Placeholder only.
// Owned by the timeline work package (bubbles, AI responses, reasoning, notices).
Item {
    id: root

    Text {
        anchors.centerIn: parent
        text: I18n.tr("desktop.timeline.placeholder")
        font.family: Theme.sans
        font.pixelSize: Theme.fontBody
        color: Theme.subtle
    }
}
