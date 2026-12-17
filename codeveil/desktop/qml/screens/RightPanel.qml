import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"
import "../panel"
import "dialogs"

// Context panel (right column): what the AI will see or has seen. Three tabs:
// Files (attachments to send and fragments already sent in this chat), Names
// (NEW_ names the AI invented that still need a real name) and Review
// (preview before sending and the last send review). Width is set by
// the parent (appState.panelWidth) and changed by the handle on its left edge.
Rectangle {
    id: root
    color: Theme.bg
    Accessible.role: Accessible.Pane
    Accessible.name: I18n.tr("panel.label")

    readonly property bool onFiles: appState.contextTab === "files"
    readonly property bool onNames: appState.contextTab === "names"

    PanelHandle {
        height: parent.height
        z: 2
    }

    Segmented {
        id: tabs
        objectName: "contextTabs"
        x: 16
        y: 14
        Accessible.name: I18n.tr("context.tabs")
        options: [
            { value: "files", label: I18n.tr("context.tabFiles", { count: composer.attachments.shownCount }) },
            { value: "names", label: (chats.current.newCount || 0) > 0
                                      ? I18n.tr("context.tabNamesCount", { count: chats.current.newCount })
                                      : I18n.tr("context.tabNames") },
            { value: "review", label: I18n.tr("context.tabReview") }
        ]
        current: appState.contextTab
        onPicked: (value) => appState.setContextTab(value)
    }

    Flickable {
        id: flick
        anchors.fill: parent
        anchors.leftMargin: 16
        anchors.rightMargin: 14
        anchors.topMargin: tabs.y + tabs.height + 12
        contentWidth: width
        contentHeight: (root.onFiles ? filesView.implicitHeight
                        : root.onNames ? namesView.implicitHeight : reviewColumn.implicitHeight) + 14
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: AppScrollBar {}

        // The preview is the first thing in the Review tab: bring it into view.
        Connections {
            target: review
            function onPreviewVisibleChanged() { if (review.previewVisible) flick.contentY = 0 }
        }
        Connections {
            target: appState
            function onContextTabChanged() { flick.contentY = 0 }
        }

        FilesView {
            id: filesView
            width: flick.width
            visible: root.onFiles
            onSentClicked: (blockId, name, view) => blockDialog.showView(blockId, name, view)
            onPairClicked: (index, view) => pairDialog.show(index, view)
            onSentPairClicked: (baseId, headId, view) => pairDialog.showSent(baseId, headId, view)
        }

        NamesView {
            id: namesView
            width: flick.width
            visible: root.onNames
        }

        ColumnLayout {
            id: reviewColumn
            width: flick.width
            spacing: 12
            visible: !root.onFiles && !root.onNames

            ReviewCard {
                Layout.fillWidth: true
                onPromptRequested: promptDialog.open()
                onPendingFileOpened: (index) => pairDialog.show(index, "sent")
                onSentFileOpened: (blockId, name) => blockDialog.showView(blockId, name, "sent")
                onSentPairOpened: (baseId, headId) => pairDialog.showSent(baseId, headId, "sent")
            }
        }
    }

    PromptDialog { id: promptDialog }
    BlockVersionsDialog { id: blockDialog; objectName: "contextBlockDialog" }
    PairCompareDialog { id: pairDialog; objectName: "contextPairDialog" }

    // The last sent block of one side ("base" / "head") of a pull request
    // file of the open chat, by its name ("folder/File.kt" or the file
    // name alone, as an answer's code block names it); "" if none.
    function sentSide(name, side) {
        const files = chats.current.prFiles || []
        const file = files.find(f => f.name === name)
            || files.find(f => name.endsWith("/" + f.name) || f.name.endsWith("/" + name))
        if (!file)
            return ""
        const items = file.items.filter(i => i.side === side)
        return items.length ? items[items.length - 1].blockId : ""
    }
    // A pull request file clicked in a chat bubble: its compare window, on
    // Changes for a modified file (the window lists every version sent).
    Connections {
        target: appState
        function onSentFileRequested(name) {
            const baseId = root.sentSide(name, "base"), headId = root.sentSide(name, "head")
            if (!baseId && !headId)
                return
            pairDialog.showSent(baseId, headId, baseId && headId ? "changes" : "code")
        }
        // A suggested fix in an answer: its lines next to the After lines
        // it replaces.
        function onFixRequested(name, code) {
            const headId = root.sentSide(name, "head")
            if (headId)
                pairDialog.showFix(headId, code)
        }
    }
}
