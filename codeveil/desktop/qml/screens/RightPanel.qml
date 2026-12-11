import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"
import "../panel"
import "dialogs"

// Context panel (right column): what the AI will see or has seen. Two tabs:
// Files (attachments to send and fragments already sent in this chat) and
// Review (preview before sending and the last send review). Width is set by
// the parent (appState.panelWidth) and changed by the handle on its left edge.
Rectangle {
    id: root
    color: Theme.bg
    Accessible.role: Accessible.Pane
    Accessible.name: I18n.tr("panel.label")

    readonly property bool onFiles: appState.contextTab === "files"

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
            { value: "files", label: I18n.tr("context.tabFiles", { count: composer.attachments.count }) },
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
        contentHeight: (root.onFiles ? filesView.implicitHeight : reviewColumn.implicitHeight) + 14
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
            onSentClicked: (blockId, name) => blockDialog.show(blockId, name)
        }

        ColumnLayout {
            id: reviewColumn
            width: flick.width
            spacing: 12
            visible: !root.onFiles

            PreviewCard { Layout.fillWidth: true }

            Card {
                Layout.fillWidth: true
                Text {
                    text: I18n.tr("review.lastSendTitle")
                    font.family: Theme.sans
                    font.pixelSize: 14
                    font.weight: Font.DemiBold
                    color: Theme.text
                }
                ReviewView {
                    Layout.fillWidth: true
                    report: review.lastReview
                }
            }
        }
    }

    BlockVersionsDialog { id: blockDialog; objectName: "contextBlockDialog" }
}
