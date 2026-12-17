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

        ModeBar { Layout.fillWidth: true }

        CodeOfferBar {
            Layout.fillWidth: true
            offering: root.offering
            question: root.offering ? root.offerQuestion() : ""
            onDismissed: root.dismissCode()
            onAccepted: root.acceptCode()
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

                FilesIndicator {}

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

                ComposerToolbar {
                    Layout.fillWidth: true
                    availableWidth: inner.width
                    hasSomething: root.hasSomething
                    onAttachFiles: filesDialog.open()
                    onAttachFolder: folderDialog.open()
                    onNewSnippet: root.openSnippet(-1)
                    onAttachImages: imagesDialog.open()
                }
            }
        }

        ComposerStatus {
            Layout.fillWidth: true
            onAnnounced: (message) => root.announce(message)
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
