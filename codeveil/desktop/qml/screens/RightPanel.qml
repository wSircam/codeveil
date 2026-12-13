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
            { value: "files", label: I18n.tr("context.tabFiles", { count: composer.attachments.count }) },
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
            onSentClicked: (blockId, name) => blockDialog.show(blockId, name)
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

            PreviewCard { Layout.fillWidth: true }

            // The last send of the open chat, in the same boxed view as the
            // preview (header, previous messages, the message sent) with its
            // review. Hidden while a preview is shown: the preview is about
            // the next send. It shows what a send carries as soon as it
            // starts, and fades when it changes.
            Card {
                id: lastSentCard
                Layout.fillWidth: true
                visible: !review.previewVisible
                objectName: "lastSentCard"
                // What is on screen: it follows review.lastSegments through a fade.
                property var shownSegments: review.lastSegments
                readonly property bool hasSent: shownSegments.length > 0
                Connections {
                    target: review
                    function onLastSentChanged() {
                        const next = review.lastSegments
                        if (!lastSentCard.hasSent || next.length === 0 || !Theme.motion) {
                            swap.stop()
                            lastSentCard.shownSegments = next
                            lastSentBox.opacity = 1
                        } else {
                            swap.restart()
                        }
                    }
                }
                SequentialAnimation {
                    id: swap
                    NumberAnimation { target: lastSentBox; property: "opacity"; to: 0; duration: Theme.animMs; easing.type: Theme.easeExit }
                    ScriptAction { script: lastSentCard.shownSegments = review.lastSegments }
                    NumberAnimation { target: lastSentBox; property: "opacity"; to: 1; duration: Theme.slideMs; easing.type: Theme.ease }
                }

                Text {
                    Layout.fillWidth: true
                    text: I18n.tr("review.lastSentTitle")
                    wrapMode: Text.Wrap
                    font.family: Theme.sans
                    font.pixelSize: 14
                    font.weight: Font.DemiBold
                    color: Theme.text
                }
                Text {
                    Layout.fillWidth: true
                    visible: lastSentCard.hasSent
                    text: I18n.tr("review.lastSentHint")
                    wrapMode: Text.Wrap
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontSmall
                    color: Theme.subtle
                }
                PromptSegments {
                    id: lastSentBox
                    objectName: "lastSentSegments"
                    Layout.fillWidth: true
                    visible: lastSentCard.hasSent
                    segments: lastSentCard.shownSegments
                }

                Text {
                    text: I18n.tr("review.lastSendTitle")
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontBody
                    font.weight: Font.DemiBold
                    color: Theme.text
                }
                ReviewView {
                    Layout.fillWidth: true
                    report: review.lastReview
                }

                Flow {
                    Layout.fillWidth: true
                    visible: lastSentCard.hasSent
                    spacing: 8
                    AccentButton {
                        id: copySentButton
                        property bool copied: false
                        outlined: true
                        text: I18n.tr(copied ? "common.copied" : "review.copyMessage")
                        onClicked: { review.copyLastSent(); copied = true; copiedSentTimer.restart() }
                        Timer { id: copiedSentTimer; interval: 1500; onTriggered: copySentButton.copied = false }
                    }
                    AccentButton {
                        objectName: "showPromptButton"
                        outlined: true
                        visible: review.lastPrompt !== ""
                        text: I18n.tr("review.showPrompt")
                        onClicked: promptDialog.open()
                    }
                }
            }
        }
    }

    PromptDialog { id: promptDialog }
    BlockVersionsDialog { id: blockDialog; objectName: "contextBlockDialog" }
}
