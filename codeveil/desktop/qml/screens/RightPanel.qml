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
}
