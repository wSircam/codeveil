import QtQuick
import QtQuick.Controls
import "../theme"
import "../components"

// Right-click menu of a chat message: copy the selection (when there is
// one) or the whole message. Editing a sent message (drop what follows,
// or branch from it) is on the roadmap.
AppMenu {
    id: root
    property string text: ""
    property string selectedText: ""
    property string copyLabel: I18n.tr("timeline.copyMessage")

    AppMenuItem {
        text: I18n.tr("timeline.copySelection")
        visible: root.selectedText !== ""
        height: visible ? implicitHeight : 0
        onTriggered: timeline.copyText(root.selectedText)
    }
    AppMenuItem {
        text: root.copyLabel
        enabled: root.text !== ""
        onTriggered: timeline.copyText(root.text)
    }
}
