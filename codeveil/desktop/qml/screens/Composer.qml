import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import "../theme"
import "../components"
import "../composer"
import "dialogs"

// The rounded message box (chips, field, toolbar) and the
// notice and error lines under it. All state lives in the `composer` bridge.
Item {
    id: root
    implicitHeight: column.implicitHeight + 16

    function openSnippet(index) { snippetDialog.openFor(index) }
    function focusField() { field.forceActiveFocus() }

    // The startup diagnosis follows the provider of the chosen model.
    readonly property string chosenProvider: composer.chosenProvider
    function tellStartup() {
        if (typeof startup.setChosenProvider === "function")
            startup.setChosenProvider(root.chosenProvider)
    }
    onChosenProviderChanged: tellStartup()
    Component.onCompleted: tellStartup()

    Connections {
        target: composer
        function onTextReplaced(text) {
            if (field.text !== text) field.text = text
        }
        function onSelectionReady() { attachmentsDialog.open() }
        function onSnippetRequested(index) { root.openSnippet(index) }
        function onCodeFound(offer) { root.offerCode(offer) }
    }

    // -- Code pasted in the message (composer.pastedCode) --------------------
    // The offer bar above the box: {segment, hint, code, languageId,
    // languageNameKey, name}, or {} with no offer. Accepting opens the
    // snippet dialog prefilled; the code leaves the message only when the
    // snippet is saved. The offer goes away when its code is no longer in
    // the message, on Keep as text, and when another chat opens.
    property var codeOffer: ({})
    readonly property bool offering: root.codeOffer.segment !== undefined
    property int pasteStart: -1

    function offerCode(offer) {
        root.codeOffer = offer && offer.segment !== undefined ? offer : ({})
        if (root.offering) root.announce(root.offerQuestion())
    }
    function offerQuestion() {
        return root.codeOffer.languageNameKey
            ? I18n.tr("compose.codeOfferLanguage", { language: I18n.tr(root.codeOffer.languageNameKey) })
            : I18n.tr("compose.codeOffer")
    }
    function dismissCode() { root.codeOffer = ({}) }
    function acceptCode() {
        const offer = root.codeOffer
        root.codeOffer = ({})
        snippetDialog.openFromCode(offer)
    }
    // After a paste (the field inserts first): the pasted range is from
    // where the selection started to the caret.
    function checkPaste() {
        const start = root.pasteStart
        root.pasteStart = -1
        const end = field.cursorPosition
        if (start < 0 || end <= start) return
        root.offerCode(composer.pastedCode(field.text.substring(start, end), start))
    }

    // The first attachment opens the Context panel at the Files tab, where
    // the attachments are listed (the box only shows how many there are).
    // Only one the user adds: a draft that comes back with its snippets (at
    // start or when a chat opens) leaves the panel as it was.
    property int attachmentCount: composer.attachments.count
    onAttachmentCountChanged: {
        if (attachmentCount > 0 && !root.hadAttachments && !chatLoading.running)
            appState.showContext("files")
        root.hadAttachments = attachmentCount > 0
    }
    property bool hadAttachments: false
    Timer { id: chatLoading; interval: 1500; running: true }
    Connections {
        target: appState
        function onOpenChatIdChanged() {
            chatLoading.restart()
            root.dismissCode()
        }
    }

    // A chat or a draft was opened: type right away.
    Connections {
        target: events
        function onChatOpened() { Qt.callLater(() => { if (field.enabled) field.forceActiveFocus() }) }
    }

    // Ctrl+V with an image in the clipboard works from anywhere in the composer
    // (the field handles its own focus first; keys bubble up to this item).
    Keys.onPressed: (event) => {
        if (event.matches(StandardKey.Paste) && composer.pasteImage()) event.accepted = true
    }

    // -- Name autocomplete (composer.suggestNames, local only) ---------------
    // Suggestions for the words before the caret: {start, items}.
    property var suggestion: ({ start: -1, items: [] })
    property int suggestionIndex: 0
    // Set when the user typed: a caret move alone closes the list.
    property bool namesDirty: false
    // Something to review or send: with an empty box the eye, Send and
    // Enter do nothing (no "write a message" error that moves the layout).
    readonly property bool hasSomething: composer.text.trim() !== "" || composer.attachments.count > 0
    readonly property bool suggesting: suggestion.items.length > 0 && field.activeFocus

    function closeNames() {
        if (suggestion.items.length > 0) suggestion = ({ start: -1, items: [] })
        suggestionIndex = 0
    }
    function refreshNames() {
        if (!namesDirty) { closeNames(); return }
        namesDirty = false
        const found = composer.suggestNames(field.text, field.cursorPosition)
        suggestion = found
        suggestionIndex = 0
        if (found.items.length > 0)
            announce(I18n.tr("compose.suggestionsCount", { count: found.items.length }))
    }
    function acceptName(index) {
        const name = suggestion.items[index]
        const start = suggestion.start
        const end = field.cursorPosition
        closeNames()
        if (!name || start < 0 || start > end) return
        field.remove(start, end)
        field.insert(start, name)
        namesDirty = false
        field.cursorPosition = start + name.length
    }
    function suggestionKey(event) {
        const count = suggestion.items.length
        if (event.key === Qt.Key_Down) { suggestionIndex = (suggestionIndex + 1) % count; return true }
        if (event.key === Qt.Key_Up) { suggestionIndex = (suggestionIndex + count - 1) % count; return true }
        if (event.key === Qt.Key_Escape) { closeNames(); return true }
        const plain = !(event.modifiers & (Qt.ShiftModifier | Qt.ControlModifier | Qt.MetaModifier | Qt.AltModifier))
        if (plain && (event.key === Qt.Key_Tab || event.key === Qt.Key_Return || event.key === Qt.Key_Enter)) {
            acceptName(suggestionIndex)
            return true
        }
        return false
    }

    function announce(message) {
        if (message !== "" && typeof Accessible.announce === "function")
            Accessible.announce(message, Accessible.Polite)
    }

    ColumnLayout {
        id: column
        x: (parent.width - width) / 2
        y: 8
        width: Math.min(920, parent.width - 48)
        spacing: 6

        // Editing a sent message, or the first message of a fork: what the
        // send will do, and Cancel.
        Rectangle {
            id: modeBar
            objectName: "composerModeBar"
            readonly property bool editing: composer.editingTurn > 0
            readonly property bool forking: composer.forkTitle !== ""
            Layout.fillWidth: true
            Layout.preferredHeight: (editing || forking) ? modeRow.implicitHeight + 14 : 0
            visible: Layout.preferredHeight > 0
            opacity: (editing || forking) ? 1 : 0
            clip: true
            radius: Theme.radius
            color: Theme.accentSoft
            Behavior on Layout.preferredHeight { NumberAnimation { duration: Theme.animMs; easing.type: Theme.ease } }
            Behavior on opacity { NumberAnimation { duration: Theme.animMs; easing.type: Theme.ease } }
            RowLayout {
                id: modeRow
                x: 12
                y: 7
                width: parent.width - 24
                spacing: 8
                Icon {
                    name: modeBar.forking ? "chat" : "back"
                    size: 14
                    color: Theme.accent
                }
                Text {
                    Layout.fillWidth: true
                    text: modeBar.editing
                          ? I18n.tr("compose.editingMessage", { number: composer.editingNumber })
                          : I18n.tr("compose.forking", { title: composer.forkTitle })
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontSmall
                    color: Theme.text
                }
                AccentButton {
                    objectName: "composerModeCancel"
                    outlined: true
                    implicitHeight: 26
                    text: I18n.tr("common.cancel")
                    onClicked: modeBar.editing ? composer.cancelEdit() : composer.cancelFork()
                }
            }
        }

        // Code pasted in the message: offer to turn it into a snippet.
        Rectangle {
            id: codeBar
            objectName: "codeOfferBar"
            Layout.fillWidth: true
            Layout.preferredHeight: root.offering ? codeRow.implicitHeight + 16 : 0
            visible: Layout.preferredHeight > 0
            opacity: root.offering ? 1 : 0
            clip: true
            radius: Theme.radius
            color: Theme.accentSoft
            Behavior on Layout.preferredHeight { NumberAnimation { duration: Theme.animMs; easing.type: Theme.ease } }
            Behavior on opacity { NumberAnimation { duration: Theme.animMs; easing.type: Theme.ease } }
            Accessible.role: Accessible.AlertMessage
            Accessible.name: root.offering ? root.offerQuestion() : ""
            RowLayout {
                id: codeRow
                x: 12
                y: 8
                width: parent.width - 24
                spacing: 8
                Icon {
                    Layout.alignment: Qt.AlignTop
                    Layout.topMargin: 1
                    name: "code"
                    size: 14
                    color: Theme.accent
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Text {
                        Layout.fillWidth: true
                        text: root.offering ? root.offerQuestion() : ""
                        wrapMode: Text.Wrap
                        textFormat: Text.PlainText
                        font.family: Theme.sans
                        font.pixelSize: Theme.fontSmall
                        font.weight: Font.DemiBold
                        color: Theme.text
                    }
                    Text {
                        Layout.fillWidth: true
                        text: I18n.tr("compose.codeOfferWhy")
                        wrapMode: Text.Wrap
                        font.family: Theme.sans
                        font.pixelSize: Theme.fontSmall
                        color: Theme.subtle
                    }
                }
                AccentButton {
                    objectName: "codeOfferDismiss"
                    outlined: true
                    implicitHeight: 26
                    text: I18n.tr("compose.codeOfferDismiss")
                    onClicked: root.dismissCode()
                }
                AccentButton {
                    objectName: "codeOfferAccept"
                    implicitHeight: 26
                    text: I18n.tr("compose.codeOfferAccept")
                    onClicked: root.acceptCode()
                }
            }
        }

        Rectangle {
            id: box
            Layout.fillWidth: true
            Layout.preferredHeight: inner.implicitHeight + 24
            radius: 16
            color: Theme.panel
            opacity: composer.archived ? 0.6 : 1
            border.width: field.activeFocus ? 2 : 1
            border.color: field.activeFocus ? Theme.accent : Theme.borderStrong
            Behavior on border.color { ColorAnimation { easing.type: Theme.ease; duration: Theme.hoverMs } }

            ColumnLayout {
                id: inner
                x: 14
                y: 12
                width: parent.width - 28
                spacing: 8

                // Compact attachments indicator: the list lives in the
                // Context panel (Files tab) so many files do not crowd the box.
                AbstractButton {
                    id: filesIndicator
                    objectName: "filesIndicator"
                    visible: composer.attachments.count > 0
                    hoverEnabled: true
                    focusPolicy: Qt.TabFocus
                    implicitHeight: 26
                    implicitWidth: filesRow.implicitWidth + 16
                    // Pull request files that were not sent: the chip says how
                    // many in red and opens the Context panel, which says why.
                    readonly property int skipped: composer.prSkipped.length
                    onClicked: appState.showContext("files")
                    Accessible.name: I18n.tr("compose.files", { count: composer.attachments.shownCount })
                                     + (skipped > 0 ? ", " + I18n.tr("compose.filesSkipped", { count: skipped }) : "")
                    Accessible.description: skipped > 0 ? I18n.tr("compose.filesSkippedLabel")
                                                        : I18n.tr("compose.filesLabel")
                    ToolTip.visible: hovered
                    ToolTip.text: skipped > 0 ? I18n.tr("compose.filesSkippedLabel") : I18n.tr("compose.filesLabel")
                    ToolTip.delay: 600
                    // Blinks when pull request files were not sent (and the
                    // send was held): the border pulses three times.
                    property real pulse: 0
                    SequentialAnimation {
                        id: skippedBlink
                        loops: 3
                        NumberAnimation { target: filesIndicator; property: "pulse"; to: 1; duration: 260; easing.type: Easing.OutQuad }
                        NumberAnimation { target: filesIndicator; property: "pulse"; to: 0; duration: 260; easing.type: Easing.InQuad }
                    }
                    Connections {
                        target: composer
                        function onSkippedAttention() { skippedBlink.restart() }
                    }
                    background: Rectangle {
                        radius: 6
                        color: filesIndicator.pulse > 0
                               ? Qt.rgba(Theme.error.r, Theme.error.g, Theme.error.b, 0.28 * filesIndicator.pulse)
                               : (filesIndicator.hovered ? Theme.border : Theme.sunken)
                        border.width: filesIndicator.visualFocus ? 2 : (filesIndicator.skipped > 0 ? 1 + filesIndicator.pulse : 0)
                        border.color: filesIndicator.visualFocus ? Theme.focusRing : Theme.error
                        Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.hoverMs } }
                    }
                    contentItem: Item {
                        implicitWidth: filesRow.implicitWidth
                        implicitHeight: filesRow.implicitHeight
                        Row {
                            id: filesRow
                            anchors.centerIn: parent
                            spacing: 6
                            Icon {
                                anchors.verticalCenter: parent.verticalCenter
                                name: "file"
                                size: 13
                                color: Theme.subtle
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: I18n.tr("compose.files", { count: composer.attachments.shownCount })
                                font.family: Theme.sans
                                font.pixelSize: 12
                                color: Theme.text
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                visible: filesIndicator.skipped > 0
                                text: "\u00b7 " + I18n.tr("compose.filesSkipped", { count: filesIndicator.skipped })
                                font.family: Theme.sans
                                font.pixelSize: 12
                                color: Theme.error
                            }
                            Icon {
                                anchors.verticalCenter: parent.verticalCenter
                                name: "panel"
                                size: 13
                                color: Theme.subtle
                            }
                        }
                    }
                }

                // Message field
                Flickable {
                    id: fieldFlick
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.max(44, Math.min(field.implicitHeight, 200))
                    contentWidth: width
                    contentHeight: field.implicitHeight
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: AppScrollBar {}

                    TextArea {
                        id: field
                        objectName: "messageField"
                        width: fieldFlick.width
                        enabled: composer.inputEnabled
                        wrapMode: TextArea.Wrap
                        padding: 0
                        leftPadding: 2
                        font.family: Theme.mono
                        font.pixelSize: 13
                        color: Theme.text
                        selectionColor: Theme.accent
                        selectedTextColor: Theme.textOnAccent
                        selectByMouse: true
                        background: null
                        Accessible.name: I18n.tr("compose.message")
                        // Own placeholder: the built-in one would use the monospace font of the text.
                        Text {
                            x: field.leftPadding
                            visible: field.text.length === 0 && field.preeditText.length === 0
                            width: field.width - field.leftPadding
                            text: I18n.tr(composer.placeholderKey)
                            elide: Text.ElideRight
                            font.family: Theme.sans
                            font.pixelSize: 13
                            color: Theme.placeholder
                        }
                        onCursorRectangleChanged: {
                            const r = cursorRectangle
                            if (r.y < fieldFlick.contentY) fieldFlick.contentY = r.y
                            else if (r.y + r.height > fieldFlick.contentY + fieldFlick.height)
                                fieldFlick.contentY = r.y + r.height - fieldFlick.height
                        }
                        onTextChanged: {
                            composer.text = text
                            if (root.offering && text.indexOf(root.codeOffer.segment) < 0)
                                root.dismissCode()
                            root.namesDirty = true
                            Qt.callLater(root.refreshNames)
                        }
                        onCursorPositionChanged: Qt.callLater(root.refreshNames)
                        // While name suggestions are open: arrows move, Tab or
                        // Enter insert, Esc closes. Otherwise Enter sends,
                        // Shift+Enter is a new line, Ctrl+Enter reviews.
                        // Ctrl+V with an image in the clipboard adds an image chip.
                        Keys.onPressed: (event) => {
                            if (root.suggesting && root.suggestionKey(event)) {
                                event.accepted = true
                                return
                            }
                            if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                                if (!root.hasSomething && !(event.modifiers & Qt.ShiftModifier)) {
                                    event.accepted = true
                                } else if (event.modifiers & (Qt.ControlModifier | Qt.MetaModifier)) {
                                    composer.review()
                                    event.accepted = true
                                } else if (!(event.modifiers & Qt.ShiftModifier)) {
                                    composer.sendOrReview()
                                    event.accepted = true
                                }
                            } else if (event.matches(StandardKey.Paste)) {
                                if (composer.pasteImage()) {
                                    event.accepted = true
                                } else {
                                    // Text: the field pastes it; then look for code.
                                    root.pasteStart = field.selectionStart
                                    Qt.callLater(root.checkPaste)
                                }
                            }
                        }
                    }
                }

                // Loading a pull request: shown inside the box, next to the
                // link, while the field and the send buttons are blocked.
                RowLayout {
                    objectName: "prLoadingRow"
                    Layout.fillWidth: true
                    visible: composer.fetchingPr
                    spacing: 8
                    onVisibleChanged: if (visible) root.announce(I18n.tr("desktop.composer.loadingPr"))
                    Spinner {
                        running: composer.fetchingPr
                        size: 16
                    }
                    Text {
                        Layout.fillWidth: true
                        text: I18n.tr("desktop.composer.loadingPr")
                        wrapMode: Text.Wrap
                        font.family: Theme.sans
                        font.pixelSize: Theme.fontBody
                        font.weight: Font.DemiBold
                        color: Theme.accent
                        Accessible.role: Accessible.StaticText
                        Accessible.name: text
                    }
                }

                // Toolbar. Narrow box: the model combo shrinks (short name,
                // then elided) so everything stays on one row; only when even
                // the smallest combo does not fit do the combos move to their
                // own row above the buttons.
                GridLayout {
                    id: toolbar
                    objectName: "composerToolbar"
                    // Width the row needs with full or short combos (fixed
                    // parts + the tokens button, whose text varies), plus a
                    // little free space: below it the layout steps down.
                    readonly property real fixedWidth: 34 + tokensButton.fullWidth + 30 + 34
                                                       + columnSpacing * 6 + 24
                    // Combos sized to their content: the model gets more room
                    // (capped, then elided) than the reasoning effort.
                    readonly property real modelFull: Math.min(240, Math.max(120,
                        modelCombo.fitFor(composer.modelOptions.map(o => o.label))))
                    readonly property real modelShort: Math.min(170, Math.max(100,
                        modelCombo.fitFor(composer.modelOptions.map(o => o.short))))
                    readonly property real reasoningWidth: Math.max(80,
                        reasoningCombo.fitFor(composer.reasoningOptions.map(m => Msg.tr(m))))
                    // Smallest model combo before the combos leave the row:
                    // below the short name it elides with "...".
                    readonly property real modelMin: 96
                    // Room left for the model combo on the single row.
                    readonly property real modelRoom: inner.width - fixedWidth - reasoningWidth - 8
                    readonly property bool narrow: modelRoom < modelFull
                    readonly property bool stacked: modelRoom < modelMin
                    // A stacked row only holds the two combos: full names fit
                    // more often there.
                    readonly property bool tiny: stacked
                        && inner.width < modelShort + reasoningWidth + columnSpacing
                    readonly property real modelWidth: tiny ? inner.width
                        : stacked ? Math.min(modelFull, inner.width - reasoningWidth - columnSpacing)
                        : Math.min(modelFull, modelRoom)
                    readonly property bool shortNames: modelWidth < modelFull
                    Layout.fillWidth: true
                    columns: 7
                    columnSpacing: 6
                    rowSpacing: 6

                    IconButton {
                        id: plusButton
                        Layout.row: toolbar.stacked ? 1 : 0
                        Layout.column: 0
                        round: true
                        iconName: "plus"
                        tip: I18n.tr("attach.title")
                        Accessible.name: I18n.tr("attach.label")
                        enabled: composer.inputEnabled && !composer.scanning
                        opacity: enabled ? 1 : 0.5
                        onClicked: plusMenu.popup(plusButton, 0, -plusMenu.implicitHeight - 4)
                        AppMenu {
                            id: plusMenu
                            AppMenuItem {
                                text: I18n.tr("attach.files")
                                onTriggered: filesDialog.open()
                            }
                            AppMenuItem {
                                text: I18n.tr("attach.folder")
                                onTriggered: folderDialog.open()
                            }
                            AppMenuItem {
                                text: I18n.tr("attach.snippet")
                                onTriggered: root.openSnippet(-1)
                            }
                            AppMenuItem {
                                text: I18n.tr("attach.image")
                                onTriggered: imagesDialog.open()
                            }
                        }
                    }

                    // Model and reasoning effort, each sized to its content
                    // (the model gets more room); on their own row when stacked.
                    GridLayout {
                        Layout.row: 0
                        Layout.column: toolbar.stacked ? 0 : 1
                        Layout.columnSpan: toolbar.stacked ? 7 : 2
                        Layout.fillWidth: toolbar.tiny
                        // Too narrow for both side by side: one above the other.
                        columns: toolbar.tiny ? 1 : 2
                        columnSpacing: toolbar.columnSpacing
                        rowSpacing: toolbar.rowSpacing

                        AppCombo {
                            id: modelCombo
                            objectName: "modelCombo"
                            compact: true
                            pill: true
                            implicitWidth: toolbar.modelWidth
                            model: composer.modelOptions.length > 0
                                   ? composer.modelOptions.map(o => toolbar.shortNames ? o.short : o.label)
                                   : [I18n.tr("model.none")]
                            currentIndex: composer.modelOptions.length > 0 ? composer.modelIndex : 0
                            enabled: composer.modelOptions.length > 0
                            onActivated: (index) => composer.setModel(index)
                            Accessible.name: I18n.tr("model.label")
                            ToolTip.visible: hovered && !popup.visible
                            ToolTip.text: I18n.tr("model.label")
                            ToolTip.delay: 600
                        }

                        AppCombo {
                            id: reasoningCombo
                            objectName: "reasoningCombo"
                            compact: true
                            pill: true
                            implicitWidth: toolbar.reasoningWidth
                            Layout.fillWidth: toolbar.tiny
                            model: composer.reasoningOptions.map(m => Msg.tr(m))
                            currentIndex: composer.reasoningIndex
                            enabled: composer.reasoningEnabled
                            onActivated: (index) => composer.setReasoning(index)
                            Accessible.name: I18n.tr("reasoning.label")
                            ToolTip.visible: hovered && !popup.visible
                            ToolTip.text: I18n.tr("reasoning.title")
                            ToolTip.delay: 600
                        }
                    }

                    Item {
                        Layout.row: toolbar.stacked ? 1 : 0
                        Layout.column: toolbar.stacked ? 1 : 3
                        Layout.columnSpan: toolbar.stacked ? 3 : 1
                        Layout.fillWidth: true
                    }

                    TokensButton {
                        id: tokensButton
                        Layout.row: toolbar.stacked ? 1 : 0
                        Layout.column: 4
                        // The button row of a very narrow box cannot hold the figures.
                        iconOnly: toolbar.stacked && inner.width < toolbar.fixedWidth + 8
                    }

                    IconButton {
                        Layout.row: toolbar.stacked ? 1 : 0
                        Layout.column: 5
                        iconName: "eye"
                        tip: I18n.tr("compose.reviewTitle")
                        Accessible.name: I18n.tr("compose.review")
                        enabled: composer.canSend && root.hasSomething
                        opacity: enabled ? 1 : 0.5
                        onClicked: composer.review()
                    }

                    // Round accent send button (direct send, no preview)
                    AbstractButton {
                        id: sendButton
                        Layout.row: toolbar.stacked ? 1 : 0
                        Layout.column: 6
                        implicitWidth: 34
                        implicitHeight: 34
                        enabled: composer.canSend && root.hasSomething
                        hoverEnabled: true
                        focusPolicy: Qt.TabFocus
                        onClicked: composer.sendOrReview()
                        Accessible.name: I18n.tr("compose.send")
                        background: Rectangle {
                            radius: width / 2
                            color: sendButton.hovered && sendButton.enabled ? Theme.accentHover : Theme.accent
                            opacity: sendButton.enabled ? 1 : 0.4
                            Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.hoverMs } }
                        }
                        contentItem: Item {
                            Icon {
                                anchors.centerIn: parent
                                name: "arrowUp"
                                size: 16
                                color: Theme.textOnAccent
                            }
                        }
                        ToolTip.visible: hovered
                        ToolTip.text: I18n.tr("compose.sendTitle")
                        ToolTip.delay: 600
                    }
                }
            }
        }

        // Setup is missing in a chat that already has history (a new draft
        // shows the empty state instead): point to the provider setup.
        RowLayout {
            Layout.fillWidth: true
            visible: startup.needsSetup && !startup.draftBlocked
            spacing: 10
            Text {
                Layout.fillWidth: true
                text: I18n.tr("startup.composerNotice")
                wrapMode: Text.Wrap
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                color: Theme.error
                Accessible.role: Accessible.AlertMessage
                Accessible.name: text
            }
            AccentButton {
                objectName: "setupNoticeButton"
                outlined: true
                text: I18n.tr("startup.composerNoticeButton")
                onClicked: startup.openSettings()
            }
        }

        // CODEVEIL_HOME can be read by other accounts (checked at startup).
        Text {
            objectName: "homePermsNotice"
            Layout.fillWidth: true
            visible: text !== ""
            text: Msg.tr(startup.homeNotice)
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.error
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
        }

        // Reading files (with the spinner), or a composer notice.
        LoadingLabel {
            visible: composer.scanning
            text: I18n.tr("desktop.composer.reading")
            pixelSize: Theme.fontSmall
            onVisibleChanged: if (visible) root.announce(text)
        }
        Text {
            Layout.fillWidth: true
            visible: text !== ""
            text: composer.scanning || composer.fetchingPr ? "" : Msg.tr(composer.notice)
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
            Accessible.role: Accessible.StaticText
            Accessible.name: text
            onTextChanged: (value) => root.announce(value)
        }

        // Send and attach errors (provider errors verbatim after their label).
        // A send blocked for leaks gets a Review button: it opens the leak
        // report in the right panel, where the user can send anyway.
        RowLayout {
            Layout.fillWidth: true
            visible: errorText.text !== ""
            spacing: 10
            Text {
                id: errorText
                Layout.fillWidth: true
                text: Msg.tr(composer.error)
                wrapMode: Text.Wrap
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                color: Theme.error
                Accessible.role: Accessible.AlertMessage
                Accessible.name: text
                onTextChanged: (value) => root.announce(value)
            }
            AccentButton {
                objectName: "leaksReviewButton"
                visible: composer.errorOffersReview
                outlined: true
                text: I18n.tr("send.leaksReview")
                onClicked: composer.review()
            }
        }

        // Usage warning, always visible under the box.
        Text {
            Layout.fillWidth: true
            Layout.topMargin: 2
            text: I18n.tr("desktop.footer.note") + " "
                  + "<a href=\"#\" style=\"color:" + Theme.subtle + "\">"
                  + I18n.tr("desktop.footer.whatIsSent") + "</a>"
            textFormat: Text.RichText
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
            linkColor: Theme.subtle
            onLinkActivated: events.reviewRequested()
            HoverHandler { cursorShape: parent.hoveredLink !== "" ? Qt.PointingHandCursor : Qt.ArrowCursor }
        }
    }

    FileDialog {
        id: filesDialog
        title: I18n.tr("attach.dialogTitle")
        fileMode: FileDialog.OpenFiles
        nameFilters: [
            I18n.tr("desktop.composer.supportedFiles", { list: composer.extensions.join(", ") })
                + " (" + composer.extensions.map(e => "*" + e).join(" ") + ")"
        ]
        onAccepted: composer.attachFiles(selectedFiles)
    }

    FolderDialog {
        id: folderDialog
        title: I18n.tr("desktop.composer.chooseFolder")
        onAccepted: composer.attachFolder(selectedFolder)
    }

    FileDialog {
        id: imagesDialog
        title: I18n.tr("desktop.composer.chooseImages")
        fileMode: FileDialog.OpenFiles
        nameFilters: [I18n.tr("desktop.composer.imageFiles") + " (*.png *.jpg *.jpeg *.gif *.webp *.bmp)"]
        onAccepted: composer.attachImages(selectedFiles)
    }

    NameSuggestions {
        id: nameList
        target: field
        items: root.suggestion.items
        current: root.suggestionIndex
        shown: root.suggesting
        onPicked: (index) => root.acceptName(index)
    }

    SnippetDialog {
        id: snippetDialog
        onCodeKept: (offer) => {
            if (composer.text.indexOf(offer.segment) >= 0) root.offerCode(offer)
        }
    }
    AttachmentsDialog { id: attachmentsDialog }
}
