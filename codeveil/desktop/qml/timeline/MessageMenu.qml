import QtQuick
import QtQuick.Controls
import "../theme"
import "../components"

// Menu of a chat message (right click, or the "..." button of a sent
// message): copy the selection (when there is one) or the whole message,
// and for a sent message of the user, Edit (drop it and what follows when
// the edit is sent) and Fork from here (a new chat with the history up to
// this message).
AppMenu {
    id: root
    property string text: ""
    property string selectedText: ""
    property string copyLabel: I18n.tr("timeline.copyMessage")
    // A sent user message that can be edited or forked.
    property bool editable: false
    property bool forkable: false
    signal editRequested()
    signal forkRequested()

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
    AppMenuItem {
        text: I18n.tr("timeline.editMessage")
        visible: root.editable
        height: visible ? implicitHeight : 0
        onTriggered: root.editRequested()
    }
    AppMenuItem {
        text: I18n.tr("timeline.forkMessage")
        visible: root.forkable
        height: visible ? implicitHeight : 0
        onTriggered: root.forkRequested()
    }
}
