import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// The Review tab's card: the preview of the next send while
// review.previewVisible, otherwise the last send of the open chat. Both
// use the same layout, so on a swap the parts they share keep their place
// and only what differs fades out and back in.
Card {
    id: root
    objectName: "reviewCard"
    readonly property var pv: review.preview

    // What is on screen; it follows the bridge through the swap animation.
    property bool showPreview: review.previewVisible
    property var shownSegments: review.previewVisible ? (review.preview.segments || []) : review.lastSegments
    readonly property bool hasSent: review.lastSegments.length > 0
    // Swap state: `fade` goes 1 -> 0 -> 1; the boxes in changedKeys follow
    // it, and so does everything that belongs to one view only when the
    // view itself changes (modeSwap).
    property real fade: 1
    property bool modeSwap: false
    property var changedKeys: []
    property bool pending: false
    readonly property real modeFade: modeSwap ? fade : 1
    readonly property bool hasIssues: showPreview && (!!pv.error || !!pv.hasErrors || (pv.leaks || []).length > 0)

    function canSendNow() { return typeof composer.sendReviewed === "function" }

    function targetSegments(preview) {
        return preview ? (review.preview.segments || []) : review.lastSegments
    }
    function partOf(list, key) {
        for (let i = 0; i < list.length; i++) if (list[i].key === key) return list[i]
        return null
    }
    // Part keys whose box changes between two segment lists.
    function diffKeys(before, after) {
        const out = []
        const keys = []
        const lists = [before || [], after || []]
        for (let l = 0; l < lists.length; l++)
            for (let j = 0; j < lists[l].length; j++)
                if (keys.indexOf(lists[l][j].key) < 0) keys.push(lists[l][j].key)
        for (let i = 0; i < keys.length; i++) {
            const a = root.partOf(before || [], keys[i])
            const b = root.partOf(after || [], keys[i])
            if (!a || !b || a.text !== b.text || a.titleKey !== b.titleKey) out.push(keys[i])
        }
        return out
    }
    function swapTo(preview) {
        const next = root.targetSegments(preview)
        if (!Theme.motion || !root.visible || (preview === root.showPreview
                && root.diffKeys(root.shownSegments, next).length === 0)) {
            swap.stop()
            root.fade = 1
            root.modeSwap = false
            root.changedKeys = []
            root.showPreview = preview
            root.shownSegments = next
            return
        }
        if (!swap.running) {
            root.changedKeys = root.diffKeys(root.shownSegments, next)
            root.modeSwap = preview !== root.showPreview
        } else {
            root.changedKeys = root.diffKeys([], root.shownSegments.concat(next))
            root.modeSwap = root.modeSwap || preview !== root.showPreview
        }
        root.pending = preview
        swap.restart()
    }

    Component.onCompleted: {
        // Plain values from here on: the swap animation moves them.
        root.showPreview = review.previewVisible
        root.shownSegments = root.targetSegments(review.previewVisible)
    }

    Connections {
        target: review
        function onPreviewVisibleChanged() { root.swapTo(review.previewVisible) }
        function onPreviewChanged() {
            if (review.previewVisible && root.showPreview && !swap.running)
                root.shownSegments = review.preview.segments || []
        }
        function onLastSentChanged() {
            if (!review.previewVisible) root.swapTo(false)
        }
    }
    // Editing the message or its snippets makes the preview out of date:
    // it closes with its leaks, and the card shows the last send again.
    Connections {
        target: composer
        function onTextChanged() { review.contentChanged() }
    }
    Connections {
        target: composer.attachments
        function onCountChanged() { review.contentChanged() }
    }

    SequentialAnimation {
        id: swap
        NumberAnimation { target: root; property: "fade"; to: 0; duration: Theme.animMs; easing.type: Theme.easeExit }
        ScriptAction {
            script: {
                root.showPreview = root.pending
                root.shownSegments = root.targetSegments(root.pending)
            }
        }
        NumberAnimation { target: root; property: "fade"; to: 1; duration: Theme.slideMs; easing.type: Theme.ease }
        ScriptAction { script: { root.modeSwap = false; root.changedKeys = [] } }
    }

    signal promptRequested()
    // A file row of the preview (a pending snippet: its index) or of the
    // last send (a sent block) asks for its window.
    signal pendingFileOpened(int index)
    signal sentFileOpened(string blockId, string name)
    // A sent pull request file: its compare window, both sides.
    signal sentPairOpened(string baseId, string headId)
    function openFile(part) {
        const labels = (part.labels || []).join("\n")
        if (root.showPreview) {
            const index = composer.fileIndex(part.real || "", labels)
            if (index >= 0) root.pendingFileOpened(index)
            return
        }
        const pair = chats.pairFor(part.real || "", labels)
        if (pair.baseId || pair.headId) {
            root.sentPairOpened(pair.baseId || "", pair.headId || "")
            return
        }
        const block = chats.blockFor(part.real || "", labels)
        if (block.blockId) root.sentFileOpened(block.blockId, block.name)
    }
    function groupOf(part) {
        const labels = (part.labels || []).join("\n")
        return root.showPreview ? composer.fileGroup(part.real || "", labels)
                                : chats.blockGroup(part.real || "", labels)
    }

    function placeText(place) {
        const key = place.count === 1 ? "preview.leakLine" : "preview.leakLines"
        const lines = place.more > 0
            ? I18n.tr("preview.leakMoreLines", { lines: place.lines, more: place.more })
            : place.lines
        return I18n.tr(key, { segment: place.name !== "" ? place.name : I18n.tr(place.titleKey), lines: lines })
    }

    function leakText(leak) {
        let places = []
        for (let i = 0; i < leak.places.length; i++) places.push(root.placeText(leak.places[i]))
        return I18n.tr("preview.leakItem", {
            value: leak.value,
            kind: I18n.tr(leak.kindKey),
            places: places.length > 0 ? places.join("; ") : I18n.tr("preview.leakNotFound")
        })
    }


    Text {
        Layout.fillWidth: true
        text: I18n.tr(root.showPreview ? "preview.title" : "review.lastSentTitle")
        opacity: root.modeFade
        wrapMode: Text.Wrap
        font.family: Theme.sans
        font.pixelSize: 14
        font.weight: Font.DemiBold
        color: Theme.text
    }
    // The note keeps the height of the longer of its two texts, so the
    // boxes below do not move on a swap.
    Item {
        Layout.fillWidth: true
        implicitHeight: Math.max(noteA.implicitHeight, noteB.implicitHeight)
        Text {
            id: noteA
            width: parent.width
            visible: root.showPreview
            opacity: root.modeFade
            text: I18n.tr("preview.note")
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }
        Text {
            id: noteB
            width: parent.width
            visible: !root.showPreview
            opacity: root.modeFade
            text: root.hasSent ? I18n.tr("review.lastSentHint") : ""
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }
    }

    // Problems of the preview (errors, the risk switch, leaks).
    ColumnLayout {
        Layout.fillWidth: true
        spacing: 8
        visible: root.hasIssues
        opacity: root.modeFade
        ErrorText {
            Layout.fillWidth: true
            error: root.pv.error ? root.pv.error : null
            wrapKey: root.pv.blocking ? "preview.blocking" : ""
        }
        CheckBox {
            id: risk
            visible: !!root.pv.hasErrors && !root.pv.blocking
            text: I18n.tr("common.understandRisk")
            checked: review.riskAccepted
            onToggled: review.setRiskAccepted(checked)
            contentItem: Text {
                leftPadding: risk.indicator.width + 8
                text: risk.text
                verticalAlignment: Text.AlignVCenter
                font.family: Theme.sans
                font.pixelSize: Theme.fontBody
                color: Theme.text
            }
            indicator: Rectangle {
                implicitWidth: 16
                implicitHeight: 16
                y: (risk.height - height) / 2
                x: 2
                radius: 3
                color: risk.checked ? Theme.accent : Theme.panel
                border.color: risk.activeFocus ? Theme.accent : Theme.border
                Text {
                    anchors.centerIn: parent
                    visible: risk.checked
                    text: "\u2713"
                    color: Theme.textOnAccent
                    font.pixelSize: 12
                }
            }
        }

        Text {
            visible: (root.pv.leaks || []).length > 0
            Layout.fillWidth: true
            text: I18n.tr("preview.leaksTitle", { count: (root.pv.leaks || []).length })
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            font.weight: Font.DemiBold
            color: Theme.error
        }
        Text {
            visible: (root.pv.leaks || []).length > 0
            Layout.fillWidth: true
            text: I18n.tr("preview.leaksNote")
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }
        Repeater {
            model: root.pv.leaks || []
            TextEdit {
                required property var modelData
                Layout.fillWidth: true
                readOnly: true
                selectByMouse: true
                text: "\u2022 " + root.leakText(modelData)
                wrapMode: TextEdit.Wrap
                font.family: Theme.sans
                font.pixelSize: Theme.fontBody
                color: Theme.text
                selectionColor: Theme.accent
                selectedTextColor: Theme.textOnAccent
            }
        }
    }

    Text {
        visible: root.shownSegments.length > 0
        text: I18n.tr(root.showPreview ? "preview.finalText" : "review.finalTextSent")
        opacity: root.modeFade
        font.family: Theme.sans
        font.pixelSize: Theme.fontBody
        font.weight: Font.DemiBold
        color: Theme.text
    }
    PromptSegments {
        objectName: "reviewSegments"
        Layout.fillWidth: true
        visible: root.shownSegments.length > 0
        segments: root.shownSegments
        changedKeys: root.changedKeys
        fade: root.fade
        onFileOpened: (part) => root.openFile(part)
        groupOf: (part) => root.groupOf(part)
    }

    Text {
        text: I18n.tr(root.showPreview ? "preview.review" : "review.lastSendTitle")
        opacity: root.modeFade
        font.family: Theme.sans
        font.pixelSize: Theme.fontBody
        font.weight: Font.DemiBold
        color: Theme.text
    }
    ReviewView {
        Layout.fillWidth: true
        opacity: root.modeFade
        report: root.showPreview ? (root.pv.report ? root.pv.report : null) : review.lastReview
    }

    Flow {
        Layout.fillWidth: true
        visible: root.showPreview || root.hasSent
        spacing: 8
        AccentButton {
            id: copyButton
            property bool copied: false
            outlined: true
            text: I18n.tr(copied ? "common.copied" : (root.showPreview ? "preview.copyText" : "review.copyMessage"))
            sizeTexts: [I18n.tr("common.copied"), I18n.tr("preview.copyText"), I18n.tr("review.copyMessage")]
            onClicked: {
                if (root.showPreview) review.copyText()
                else review.copyLastSent()
                copied = true
                copiedTimer.restart()
            }
            Timer { id: copiedTimer; interval: 1500; onTriggered: copyButton.copied = false }
        }
        // Send (preview) or See the full prompt (last send), in one place.
        Item {
            implicitWidth: Math.max(sendButton.implicitWidth, promptButton.visible ? promptButton.implicitWidth : 0)
            implicitHeight: 32
            width: implicitWidth
            height: implicitHeight
            opacity: root.modeFade
            AccentButton {
                id: sendButton
                objectName: "previewSend"
                visible: root.showPreview
                text: I18n.tr(composer.reviewGate.always ? "compose.confirmSend" : "compose.send")
                enabled: review.canSend && root.canSendNow()
                onClicked: composer.sendReviewed(review.riskAccepted)
            }
            AccentButton {
                id: promptButton
                objectName: "showPromptButton"
                visible: !root.showPreview && review.lastPrompt !== ""
                outlined: true
                text: I18n.tr("review.showPrompt")
                onClicked: root.promptRequested()
            }
        }
    }

    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }
    ReviewGateRow { Layout.fillWidth: true }
}
