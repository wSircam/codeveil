import QtQuick
import QtQuick.Controls
import "../theme"

// The "..." menu of a chat: edit, move to a project, archive or unarchive, delete. Used by the top bar
// (open chat) and by every row of the chat list. The rules live in Python
// (chats.menuItemsFor); the dialogs belong to the host, which listens to the signals.
AppMenu {
    id: root
    property string chatId: ""
    property string chatTitle: ""   // "" for a chat without a title
    property bool archived: false

    signal editRequested(string chatId)
    signal deleteRequested(string chatId, string title)

    function run(id) {
        if (id === "edit") editRequested(chatId)
        else if (id === "move") chats.requestMove(chatId)
        else if (id === "archive") chats.archiveChat(chatId)
        else if (id === "unarchive") chats.unarchiveChat(chatId)
        else if (id === "delete") deleteRequested(chatId, chatTitle)
    }

    Repeater {
        model: chats.menuItemsFor(root.archived)
        delegate: AppMenuItem {
            required property var modelData
            text: I18n.tr(modelData.labelKey)
            onTriggered: root.run(modelData.id)
        }
    }
}
