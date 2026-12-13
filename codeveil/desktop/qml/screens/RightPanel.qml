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

            // The last message exactly as the AI received it (obfuscated),
            // always at hand, not only right after a preview. It shows what a
            // send carries as soon as it starts, and fades when it changes.
            Card {
                id: lastSentCard
                Layout.fillWidth: true
                visible: shownSent !== ""
                objectName: "lastSentCard"
                // What is on screen: it follows review.lastSent through a fade.
                property string shownSent: review.lastSent
                Connections {
                    target: review
                    function onLastSentChanged() {
                        if (lastSentCard.shownSent === "" || review.lastSent === "" || !Theme.motion) {
                            swap.stop()
                            lastSentCard.shownSent = review.lastSent
                            lastSentBox.opacity = 1
                        } else if (review.lastSent !== lastSentCard.shownSent) {
                            swap.restart()
                        }
                    }
                }
                SequentialAnimation {
                    id: swap
                    NumberAnimation { target: lastSentBox; property: "opacity"; to: 0; duration: Theme.animMs; easing.type: Theme.easeExit }
                    ScriptAction { script: lastSentCard.shownSent = review.lastSent }
                    NumberAnimation { target: lastSentBox; property: "opacity"; to: 1; duration: Theme.slideMs; easing.type: Theme.ease }
                }

                RowLayout {
                    Layout.fillWidth: true
                    Text {
                        Layout.fillWidth: true
                        text: I18n.tr("review.lastSentTitle")
                        wrapMode: Text.Wrap
                        font.family: Theme.sans
                        font.pixelSize: 14
                        font.weight: Font.DemiBold
                        color: Theme.text
                    }
                    AccentButton {
                        outlined: true
                        text: I18n.tr("common.copy")
                        onClicked: review.copyLastSent()
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: I18n.tr("review.lastSentHint")
                    wrapMode: Text.Wrap
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontSmall
                    color: Theme.subtle
                }
                Rectangle {
                    id: lastSentBox
                    Layout.fillWidth: true
                    implicitHeight: lastSentText.implicitHeight + 16
                    radius: Theme.radius
                    color: Theme.sunken
                    TextEdit {
                        id: lastSentText
                        x: 8
                        y: 8
                        width: parent.width - 16
                        text: lastSentCard.shownSent
                        textFormat: TextEdit.PlainText
                        readOnly: true
                        selectByMouse: true
                        wrapMode: TextEdit.Wrap
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontSmall
                        color: Theme.text
                        selectionColor: Theme.accentSoft
                        selectedTextColor: Theme.text
                    }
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

    PromptDialog { id: promptDialog }
    BlockVersionsDialog { id: blockDialog; objectName: "contextBlockDialog" }
}
