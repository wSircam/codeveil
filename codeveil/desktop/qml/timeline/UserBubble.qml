import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Right-aligned user message: the text, chips with the attached fragments and
// a small note (send summary, or the status of a send in progress).
Item {
    id: root
    property string text: ""
    property var fragments: []
    // A pull request review: a tag on top; the text is the user's own note.
    property bool prReview: false
    // Its link (shown and opened here only: it never travels), "" unknown.
    property string prLink: ""
    // What "Copy message" takes: the user's words and, for a pull request
    // review, its link after them (the bubble shows the link apart).
    readonly property string copyText: root.prReview && root.prLink !== ""
        ? (root.text !== "" ? root.text + " " : "") + root.prLink : root.text
    // The files sent, one per file: [{name, status}] (a pull request file
    // shows its M / A / D letter; a click opens its compare window).
    property var files: []
    property var summary: ({})
    // "" for a saved message; "sending" | "answering" | "failed" while sending.
    property string status: ""
    // While sending: "waiting" | "thinking" | "writing", and when the send
    // started (ms since the epoch) for the seconds counter.
    property string stage: ""
    property real startedMs: 0
    property int elapsedSeconds: 0
    property var error: ({})
    // false when Retry cannot help (send rejected for leaks): only Edit.
    readonly property bool retryable: !root.error || root.error.retryable !== false

    // Turn of a sent message (0: provisional bubble). A sent message can be
    // edited (in a chat that takes writes) or forked, when no send runs.
    property int turn: 0
    readonly property bool canFork: root.turn > 0 && root.status === "" && !composer.busy
                                    && !composer.isDraft
    readonly property bool canEdit: root.canFork && !composer.archived

    // Buttons of a failed send.
    signal retryClicked()
    signal editClicked()
    signal editMessage(int turn)
    signal forkMessage(int turn)
    // A pull request file of the bubble was clicked (its name).
    signal fileOpened(string name)

    implicitHeight: col.implicitHeight

    // A failed send moves the keyboard focus to its first visible button.
    function focusFirstButton() {
        if (root.status !== "failed")
            return
        const button = root.retryable ? retryButton : editButton
        button.forceActiveFocus(Qt.TabFocusReason)
    }
    onStatusChanged: if (status === "failed") Qt.callLater(root.focusFirstButton)

    readonly property bool inProgress: root.status === "sending" || root.status === "answering"
    function updateElapsed() {
        root.elapsedSeconds = root.startedMs > 0
            ? Math.max(0, Math.floor((Date.now() - root.startedMs) / 1000)) : 0
    }
    onStartedMsChanged: updateElapsed()
    Timer {
        interval: 1000
        repeat: true
        running: root.inProgress && root.startedMs > 0
        triggeredOnStart: true
        onTriggered: root.updateElapsed()
    }
    function stageText() {
        const key = root.stage === "thinking" ? "live.stageThinking"
            : root.stage === "writing" ? "live.stageWriting"
            : root.stage === "waiting" ? "live.stageWaiting"
            : (root.status === "sending" ? "timeline.sending" : "live.answering")
        if (root.stage === "" || root.startedMs <= 0)
            return I18n.tr(key)
        return I18n.tr(key) + " " + I18n.tr("live.seconds", { seconds: root.elapsedSeconds })
    }

    // Natural width of the chips on one line (bubble sizing).
    readonly property real chipsWidth: {
        if (root.prReview) {
            // Natural widths (names not cut), so the bubble grows to fit them.
            let widest = prLinkText.visible ? prLinkText.implicitWidth : 0
            for (let i = 0; i < prFileRows.count; i++) {
                const row = prFileRows.itemAt(i)
                if (row)
                    widest = Math.max(widest, row.naturalWidth)
            }
            return widest
        }
        let total = 0
        for (let i = 0; i < chips.count; i++) {
            const chip = chips.itemAt(i)
            if (chip)
                total += chip.implicitWidth + (i > 0 ? 6 : 0)
        }
        return total
    }

    function summaryText(s) {
        if (!s)
            return ""
        if (s.key)
            return I18n.tr(s.key, s.params || {})
        return s.text || ""
    }

    // Unwrapped width of the text (the widest line), to size the bubble.
    Text {
        id: natural
        visible: false
        text: root.text
        textFormat: Text.PlainText
        font.family: Theme.sans
        font.pixelSize: 14
    }

    ColumnLayout {
        id: col
        width: parent.width
        spacing: 4

        Rectangle {
            id: bubble
            Layout.alignment: Qt.AlignRight
            visible: root.text !== "" || chips.count > 0 || root.prReview || root.files.length > 0
            Layout.preferredWidth: Math.min(root.width * 0.78,
                                            Math.max(natural.implicitWidth, root.chipsWidth,
                                                     root.prReview ? prTag.implicitWidth : 0) + 28)
            implicitHeight: inner.implicitHeight + 22
            radius: Theme.radiusLarge
            color: Theme.bubble
            opacity: root.status === "sending" || root.status === "answering" ? 0.85 : 1

            TapHandler {
                acceptedButtons: Qt.RightButton
                onTapped: (point) => {
                    messageMenu.selectedText = msg.selectedText
                    messageMenu.popup()
                }
            }
            MessageMenu {
                id: messageMenu
                text: root.copyText
                editable: root.canEdit
                forkable: root.canFork
                onEditRequested: root.editMessage(root.turn)
                onForkRequested: root.forkMessage(root.turn)
            }
            HoverHandler { id: bubbleHover }

            // "..." next to a sent message: the same menu as the right click.
            IconButton {
                id: moreButton
                objectName: "messageMore"
                anchors.right: parent.left
                anchors.rightMargin: 4
                anchors.verticalCenter: parent.verticalCenter
                implicitWidth: 26
                implicitHeight: 26
                iconSize: 14
                iconName: "more"
                visible: root.canFork
                opacity: bubbleHover.hovered || hovered || messageMenu.visible || activeFocus ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: Theme.fastMs; easing.type: Theme.ease } }
                tip: I18n.tr("timeline.messageActions")
                onClicked: {
                    messageMenu.selectedText = ""
                    messageMenu.popup(moreButton, 0, moreButton.height)
                }
            }

            Column {
                id: inner
                x: 14
                y: 11
                width: bubble.width - 28
                spacing: 8

                Row {
                    id: prTag
                    objectName: "prReviewTag"
                    visible: root.prReview
                    spacing: 6
                    Icon {
                        anchors.verticalCenter: parent.verticalCenter
                        name: "eye"
                        size: 13
                        color: Theme.accent
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: I18n.tr("timeline.prReview")
                        font.family: Theme.sans
                        font.pixelSize: Theme.fontSmall
                        font.weight: Font.DemiBold
                        color: Theme.accent
                    }
                }

                // The pull request link: opens in the browser.
                Text {
                    id: prLinkText
                    objectName: "prReviewLink"
                    width: Math.min(implicitWidth, inner.width)
                    visible: root.prReview && root.prLink !== ""
                    text: root.prLink
                    textFormat: Text.PlainText
                    elide: Text.ElideMiddle
                    font.family: Theme.mono
                    font.pixelSize: 12
                    font.underline: linkHover.hovered
                    color: Theme.accent
                    Accessible.role: Accessible.Link
                    Accessible.name: I18n.tr("timeline.openPrLink")
                    Accessible.onPressAction: Qt.openUrlExternally(root.prLink)
                    HoverHandler { id: linkHover; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: Qt.openUrlExternally(root.prLink) }
                    ToolTip.visible: linkHover.hovered
                    ToolTip.delay: 600
                    ToolTip.text: I18n.tr("timeline.openPrLink")
                }

                TextEdit {
                    id: msg
                    width: inner.width
                    visible: root.text !== ""
                    text: root.text
                    textFormat: TextEdit.PlainText
                    readOnly: true
                    selectByMouse: true
                    activeFocusOnPress: false
                    // A click leaves the focus where it is (the message box), but a
                    // selection takes it, so Ctrl+C copies just the selected part.
                    onSelectedTextChanged: if (selectedText !== "" && !activeFocus) forceActiveFocus(Qt.MouseFocusReason)
                    wrapMode: TextEdit.Wrap
                    font.family: Theme.sans
                    font.pixelSize: 14
                    color: Theme.text
                    selectionColor: Theme.accent
                    selectedTextColor: Theme.textOnAccent
                }

                // A pull request's files: one per row, its sides tagged.
                Column {
                    id: prFiles
                    objectName: "prReviewFiles"
                    visible: root.prReview && root.files.length > 0
                    spacing: 4
                    Repeater {
                        id: prFileRows
                        model: root.prReview ? root.files : []
                        Row {
                            id: fileRow
                            required property var modelData
                            readonly property real naturalWidth: statusLetter.implicitWidth + fileName.implicitWidth
                                                                 + spacing
                            objectName: "prReviewFile"
                            spacing: 6
                            HoverHandler { id: fileHover; cursorShape: Qt.PointingHandCursor }
                            TapHandler { onTapped: root.fileOpened(fileRow.modelData.name) }
                            ToolTip.visible: fileHover.hovered
                            ToolTip.text: I18n.tr("context.comparePair", { name: fileRow.modelData.name })
                            ToolTip.delay: 600
                            StatusLetter {
                                id: statusLetter
                                anchors.verticalCenter: parent.verticalCenter
                                status: fileRow.modelData.status || ""
                            }
                            Icon {
                                anchors.verticalCenter: parent.verticalCenter
                                visible: !statusLetter.visible
                                name: "file"
                                size: 11
                                color: Theme.subtle
                            }
                            Text {
                                id: fileName
                                anchors.verticalCenter: parent.verticalCenter
                                width: Math.min(implicitWidth, Math.max(40, inner.width
                                                - statusLetter.implicitWidth - fileRow.spacing))
                                elide: Text.ElideMiddle
                                text: fileRow.modelData.name
                                textFormat: Text.PlainText
                                font.family: Theme.mono
                                font.pixelSize: 11
                                color: fileHover.hovered ? Theme.accent : Theme.text
                                font.underline: fileHover.hovered
                            }
                        }
                    }
                }

                Flow {
                    id: chipFlow
                    width: inner.width
                    visible: chips.count > 0 && !root.prReview
                    spacing: 6
                    Repeater {
                        id: chips
                        model: root.fragments
                        delegate: Rectangle {
                            required property string modelData
                            implicitWidth: Math.min(chipRow.implicitWidth + 16, chipFlow.width > 0 ? chipFlow.width : 9999)
                            implicitHeight: 22
                            width: implicitWidth
                            height: implicitHeight
                            radius: 11
                            color: Theme.panel
                            border.width: 1
                            border.color: Theme.border
                            Row {
                                id: chipRow
                                anchors.centerIn: parent
                                spacing: 5
                                Icon {
                                    anchors.verticalCenter: parent.verticalCenter
                                    name: "file"
                                    size: 11
                                    color: Theme.subtle
                                }
                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    // Long labels (pull request paths) are cut in the middle.
                                    width: Math.min(implicitWidth, Math.max(40, chipFlow.width - 32))
                                    elide: Text.ElideMiddle
                                    text: modelData
                                    textFormat: Text.PlainText
                                    font.family: Theme.mono
                                    font.pixelSize: 11
                                    color: Theme.text
                                }
                            }
                        }
                    }
                }
            }
        }

        LoadingLabel {
            Layout.alignment: Qt.AlignRight
            visible: root.inProgress
            text: root.stageText()
            pixelSize: Theme.fontSmall
        }

        Text {
            Layout.alignment: Qt.AlignRight
            Layout.maximumWidth: root.width
            visible: text !== ""
            text: root.status === "" ? root.summaryText(root.summary) : ""
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }

        ErrorLabel {
            Layout.alignment: Qt.AlignRight
            Layout.maximumWidth: root.width
            visible: root.status === "failed"
            prefixKey: "timeline.notSent"
            error: root.error
        }

        Row {
            Layout.alignment: Qt.AlignRight
            visible: root.status === "failed"
            spacing: 8

            AccentButton {
                id: retryButton
                objectName: "retryButton"
                // A send rejected for leaks would be rejected again: only Edit.
                visible: root.retryable
                outlined: true
                text: I18n.tr("timeline.retry")
                onClicked: root.retryClicked()
            }
            AccentButton {
                id: editButton
                objectName: "editButton"
                outlined: true
                text: I18n.tr("timeline.edit")
                onClicked: root.editClicked()
                ToolTip.visible: hovered
                ToolTip.text: I18n.tr("timeline.editTitle")
                ToolTip.delay: 500
            }
        }
    }
}
