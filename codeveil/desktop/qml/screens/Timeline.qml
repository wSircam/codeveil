import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"
import "../timeline"

// Conversation of the open chat (bridge: `timeline`). Centered column of at
// most 920 px; follows new content to the end unless the user scrolled up.
Item {
    id: root
    objectName: "timeline"

    readonly property real contentW: Math.min(920, width - 48)
    readonly property var model: timeline.model

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // Archived chat: read-only notice with Unarchive.
        Rectangle {
            Layout.fillWidth: true
            visible: timeline.archived
            implicitHeight: noticeRow.implicitHeight + 16
            color: Theme.sunken
            RowLayout {
                id: noticeRow
                x: (parent.width - root.contentW) / 2
                y: 8
                width: root.contentW
                spacing: 12
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 4
                    Text {
                        Layout.fillWidth: true
                        text: I18n.tr("chat.archivedUnarchiveFirst")
                        wrapMode: Text.Wrap
                        font.family: Theme.sans
                        font.pixelSize: Theme.fontBody
                        color: Theme.subtle
                    }
                    // Unarchive failed: shown here, the chat still has its turns.
                    ErrorLabel {
                        objectName: "unarchiveError"
                        Layout.fillWidth: true
                        error: timeline.unarchiveError
                    }
                }
                AccentButton {
                    outlined: true
                    text: I18n.tr("chat.unarchive")
                    onClicked: timeline.unarchive()
                }
            }
        }

        Flickable {
            id: flick
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: width
            contentHeight: column.implicitHeight + 40
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: AppScrollBar {}

            // true while the view sticks to the end of the conversation.
            property bool follow: true
            property bool programmatic: false

            function toEnd() {
                programmatic = true
                contentY = Math.max(0, contentHeight - height)
                programmatic = false
            }

            onContentYChanged: {
                if (!programmatic)
                    follow = contentHeight - contentY - height < 48
            }
            onContentHeightChanged: if (follow) toEnd()
            onHeightChanged: if (follow) toEnd()

            Connections {
                target: timeline
                function onChatShown() {
                    flick.follow = true
                    Qt.callLater(flick.toEnd)
                    // Entrance of the chat just opened: hidden until its
                    // turns are loaded, then it rises and fades in.
                    if (Theme.motion) {
                        enterAnim.stop()
                        column.enter = 0
                        flick.enterPending = true
                        flick.startEnter()
                    }
                }
                function onStateChanged() { flick.startEnter() }
            }
            property bool enterPending: false
            function startEnter() {
                if (enterPending && !timeline.loading) {
                    enterPending = false
                    enterAnim.restart()
                }
            }
            NumberAnimation {
                id: enterAnim
                target: column
                property: "enter"
                to: 1
                duration: Theme.slowMs
                easing.type: Theme.ease
            }

            Column {
                id: column
                // 0 -> 1 while a chat enters.
                property real enter: 1
                opacity: enter
                x: (flick.width - root.contentW) / 2
                y: 20 + (1 - enter) * 16
                width: root.contentW
                spacing: 18

                Repeater {
                    model: root.model
                    delegate: Item {
                        id: row
                        required property string kind
                        required property string text
                        required property string modelName
                        required property string reasoning
                        required property var notices
                        required property int turn
                        required property int number
                        required property var parts
                        required property var summary
                        required property var fragments
                        required property bool prReview
                        required property var files
                        required property string prLink
                        required property string status
                        required property var error
                        required property string stage
                        required property real startedMs
                        required property var timing

                        width: column.width
                        height: loader.item ? loader.item.implicitHeight : 0
                        // While a sent message is being edited, it and what
                        // follows (what the send will drop) are dimmed.
                        readonly property bool replaced: composer.editingTurn > 0 && row.turn >= composer.editingTurn
                        opacity: replaced ? 0.4 : 1
                        Behavior on opacity { NumberAnimation { duration: Theme.animMs; easing.type: Theme.ease } }

                        Loader {
                            id: loader
                            width: row.width
                            sourceComponent: row.kind === "response" ? responseC
                                : row.kind === "live" ? liveC : bubbleC
                        }

                        Component {
                            id: bubbleC
                            UserBubble {
                                width: row.width
                                text: row.text
                                prReview: row.prReview
                                prLink: row.prLink
                                fragments: row.fragments
                                files: row.files
                                summary: row.summary
                                status: row.status
                                stage: row.stage
                                startedMs: row.startedMs
                                error: row.error
                                turn: row.kind === "message" ? row.turn : 0
                                onRetryClicked: composer.retryFailed()
                                onEditClicked: composer.editFailed()
                                onEditMessage: (turn) => composer.startEdit(turn)
                                onForkMessage: (turn) => composer.startFork(turn)
                                onFileOpened: (name) => appState.openSentFile(name)
                            }
                        }
                        Component {
                            id: responseC
                            AiResponse {
                                width: row.width
                                number: row.number
                                turn: row.turn
                                model: row.modelName
                                reasoning: row.reasoning
                                parts: row.parts
                                notices: row.notices
                                text: row.text
                                timing: row.timing
                            }
                        }
                        Component {
                            id: liveC
                            LiveResponse {
                                width: row.width
                                reasoning: row.reasoning
                                text: row.text
                            }
                        }
                    }
                }
            }
        }
    }

    // Empty new chat that is ready to write: the welcome guide.
    readonly property bool showGuide: timeline.draft && root.model.count === 0
        && !timeline.loading && !startup.needsSetup
    StartGuide {
        objectName: "startGuide"
        anchors.centerIn: parent
        width: Math.min(760, root.width - 48)
        visible: root.showGuide
        steps: startup.guideSteps
    }

    // Empty, loading and error states (no turns to show).
    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(560, root.width - 48)
        visible: root.model.count === 0 && !showGuide
        spacing: 8

        Text {
            Layout.fillWidth: true
            visible: !timeline.loading && !errorLabel.visible
            text: I18n.tr(timeline.emptyKey)
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            color: Theme.subtle
        }
        LoadingLabel {
            Layout.alignment: Qt.AlignHCenter
            visible: timeline.loading
            text: I18n.tr("common.loading")
        }
        ErrorLabel {
            id: errorLabel
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            error: timeline.loadError
        }
    }
}
