import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../theme"
import "../../components"

// Create or edit a snippet: file name, language, variant, code and, for a
// snippet attached from a file, the line range (only the chosen segment
// travels). Rules live in the composer bridge (ui_logic.attachments):
// - Language has no default; a new snippet preselects the language of the
//   last snippet added in this chat (nothing in a new chat). A typed name
//   with a supported extension selects its language; choosing a language
//   moves the name's extension to that language's main one.
// - Variant shows only when the language declares variants. While the user
//   has not touched it, the variant is detected on the code (debounced); a
//   detected variant gets the AI glow (no glow under reduced motion) and the
//   "auto" tag, which stays until the user chooses a variant.
// - An attached file: the language is locked by its extension, the code is
//   read-only; only the variant and the range can change.
// - A large text is shown in a virtualized read-only line view.
// - Opened from code pasted in the message (openFromCode): language and
//   name come guessed; saving takes that code out of the message.
Popup {
    id: dlg
    objectName: "snippetDialog"
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    padding: 0
    width: Math.min(760, parent ? parent.width - 48 : 760)
    height: Math.min(620, parent ? parent.height - 48 : 620)
    closePolicy: Popup.CloseOnEscape

    property int index: -1
    property var info: ({})
    // Set when the dialog opened from code in the message (openFromCode):
    // saving the snippet takes that code out of the message.
    property var fromCode: null
    property var errorMsg: null

    // Language and Variant combo state.
    property int languageIndex: -1
    property string variantId: ""
    property bool variantTouched: false
    property bool variantAuto: false

    readonly property var languages: dlg.info.languages || []
    readonly property var currentLanguage: dlg.languageIndex >= 0 && dlg.languageIndex < dlg.languages.length
                                           ? dlg.languages[dlg.languageIndex] : null
    readonly property var variants: dlg.currentLanguage ? (dlg.currentLanguage.variants || []) : []
    readonly property bool detects: dlg.info.locked !== true && dlg.info.large !== true

    // index -1 creates a new snippet.
    function openFor(i) {
        dlg.fromCode = null
        dlg.index = i
        dlg.info = composer.snippetInfo(i)
        dlg.errorMsg = null
        glow.stop()
        dlg.languageIndex = dlg.info.languageIndex !== undefined ? dlg.info.languageIndex : -1
        languageCombo.currentIndex = dlg.languageIndex
        dlg.variantTouched = dlg.info.variantTouched === true
        dlg.variantAuto = dlg.info.variantAuto === true
        dlg.variantId = dlg.info.variant || ""
        dlg.syncVariantCombo()
        nameField.text = dlg.info.name || ""
        fromField.text = dlg.info.from || ""
        toField.text = dlg.info.to || ""
        codeArea.text = dlg.info.code || ""
        detectTimer.stop()
        dlg.open()
        nameField.forceActiveFocus()
    }

    // A new snippet with code from the message (Composer's offer bar):
    // the guessed language and name are preselected, all can change.
    function openFromCode(offer) {
        dlg.openFor(-1)
        dlg.fromCode = offer
        for (let i = 0; i < dlg.languages.length; i++)
            if (dlg.languages[i].id === offer.languageId) dlg.setLanguage(i)
        nameField.text = offer.name || ""
        codeArea.text = offer.code || ""
        detectTimer.stop()
        dlg.detect()
        nameField.forceActiveFocus()
        nameField.selectAll()
    }

    function variantIndexOf(id) {
        for (let i = 0; i < dlg.variants.length; i++)
            if (dlg.variants[i].id === id) return i
        return dlg.variants.length > 0 ? 0 : -1
    }

    function syncVariantCombo() {
        variantCombo.currentIndex = dlg.variantIndexOf(dlg.variantId)
    }

    // A new language (picked, or set by the name's extension): the variant
    // starts over (generic, detection on again).
    function setLanguage(i) {
        if (i === dlg.languageIndex) return
        dlg.languageIndex = i
        languageCombo.currentIndex = i
        glow.stop()
        dlg.variantTouched = false
        dlg.variantAuto = false
        dlg.variantId = ""
        dlg.syncVariantCombo()
        dlg.detect()
    }

    function chooseLanguage(i) {
        dlg.setLanguage(i)
        const lang = dlg.currentLanguage
        if (!lang) return
        const renamed = composer.renameForLanguage(nameField.text, lang.id)
        if (renamed !== nameField.text) nameField.text = renamed
    }

    function nameEdited() {
        const id = composer.languageForName(nameField.text)
        if (id === "") return
        for (let i = 0; i < dlg.languages.length; i++)
            if (dlg.languages[i].id === id) dlg.setLanguage(i)
    }

    function detect() {
        if (!dlg.detects || !dlg.currentLanguage || dlg.variants.length === 0) return
        const state = composer.variantState(dlg.currentLanguage.id, codeArea.text,
                                            dlg.variantTouched, dlg.variantId)
        dlg.variantId = state.variant
        dlg.variantAuto = state.auto
        dlg.syncVariantCombo()
        if (state.glow) glow.play()
        else if (!state.auto) glow.stop()
    }

    function chooseVariant(i) {
        glow.stop()
        dlg.variantTouched = true
        dlg.variantAuto = false
        dlg.variantId = i >= 0 && i < dlg.variants.length ? dlg.variants[i].id : ""
    }

    function updateSegment() {
        if (!dlg.info.attachment) return
        const segment = composer.snippetSegment(dlg.index, fromField.text, toField.text)
        dlg.errorMsg = segment.error || null
        if (segment.code !== undefined) codeArea.text = segment.code
    }

    function save() {
        if (!dlg.currentLanguage) return
        const result = composer.saveSnippet(dlg.index, nameField.text, dlg.currentLanguage.id,
                                            dlg.variants.length > 0 ? dlg.variantId : "",
                                            !dlg.variantTouched, codeArea.text,
                                            fromField.text, toField.text)
        if (result.error) {
            dlg.errorMsg = result.error
            nameField.forceActiveFocus()
            return
        }
        if (dlg.fromCode) composer.takeCode(dlg.fromCode.segment, dlg.fromCode.hint)
        dlg.fromCode = null
        dlg.close()
    }

    // Closed without saving a snippet made from the message's code: the
    // composer offers it again.
    signal codeKept(var offer)

    onClosed: {
        glow.stop()
        if (dlg.fromCode) {
            const offer = dlg.fromCode
            dlg.fromCode = null
            dlg.codeKept(offer)
        }
    }

    Timer {
        id: detectTimer
        interval: 300
        onTriggered: dlg.detect()
    }

    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; easing.type: Theme.ease; duration: Theme.animMs }
        NumberAnimation { property: "scale"; from: 0.97; to: 1; duration: Theme.animMs; easing.type: Theme.ease }
    }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; easing.type: Theme.easeExit; duration: Theme.animMs } }
    Overlay.modal: Rectangle { color: "#66000000" }
    background: Rectangle {
        radius: Theme.radiusLarge
        color: Theme.bg
        border.color: Theme.border
    }

    component FieldLabel: Text {
        font.family: Theme.sans
        font.pixelSize: Theme.fontSmall
        color: Theme.subtle
    }

    contentItem: ColumnLayout {
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 16
            Text {
                Layout.fillWidth: true
                text: dlg.info.isNew === false ? I18n.tr("snippet.editTitle") : I18n.tr("snippet.newTitle")
                font.family: Theme.sans
                font.pixelSize: 16
                font.weight: Font.DemiBold
                color: Theme.text
            }
            IconButton {
                iconName: "close"
                tip: I18n.tr("common.closeWithoutSaving")
                Accessible.name: tip
                onClicked: dlg.close()
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.margins: 16
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 4
                    FieldLabel { text: I18n.tr("snippet.fileName") }
                    AppField {
                        id: nameField
                        objectName: "snippetName"
                        Layout.fillWidth: true
                        mono: true
                        placeholderText: I18n.tr("snippet.aliasExample")
                        Accessible.name: I18n.tr("snippet.fileName")
                        onTextEdited: dlg.nameEdited()
                        onAccepted: dlg.save()
                    }
                }
                ColumnLayout {
                    spacing: 4
                    FieldLabel { text: I18n.tr("snippet.language") }
                    Item {
                        implicitWidth: languageCombo.implicitWidth
                        implicitHeight: languageCombo.implicitHeight
                        HoverHandler { id: lockHover; enabled: dlg.info.locked === true }
                        ToolTip.visible: lockHover.hovered && dlg.info.locked === true
                        ToolTip.text: I18n.tr("snippet.languageLocked")
                        ToolTip.delay: 400
                        AppCombo {
                            id: languageCombo
                            anchors.fill: parent
                            implicitWidth: 150
                            enabled: dlg.info.locked !== true
                            model: dlg.languages.map(l => I18n.tr(l.nameKey))
                            dividers: dlg.info.divider >= 0 ? [dlg.info.divider] : []
                            placeholder: I18n.tr("snippet.languagePlaceholder")
                            Accessible.name: I18n.tr("snippet.language")
                            Accessible.description: dlg.info.locked === true ? I18n.tr("snippet.languageLocked") : ""
                            onActivated: (i) => dlg.chooseLanguage(i)
                        }
                    }
                }
                ColumnLayout {
                    spacing: 4
                    visible: dlg.variants.length > 0
                    RowLayout {
                        spacing: 6
                        FieldLabel { text: I18n.tr("snippet.variant") }
                        Badge {
                            visible: dlg.variantAuto && dlg.variantId !== ""
                            text: I18n.tr("language.auto")
                        }
                    }
                    Item {
                        implicitWidth: variantCombo.implicitWidth
                        implicitHeight: variantCombo.implicitHeight
                        AppCombo {
                            id: variantCombo
                            anchors.fill: parent
                            implicitWidth: 140
                            model: dlg.variants.map(v => I18n.tr(v.nameKey))
                            Accessible.name: I18n.tr("snippet.variant")
                            Accessible.description: dlg.variantAuto && dlg.variantId !== "" ? I18n.tr("language.auto") : ""
                            onActivated: (i) => dlg.chooseVariant(i)
                        }
                        AiGlow {
                            id: glow
                            anchors.fill: parent
                            anchors.margins: -4
                        }
                    }
                }
            }

            // Line range: only for snippets attached from a file.
            ColumnLayout {
                Layout.fillWidth: true
                visible: dlg.info.attachment === true
                spacing: 4
                RowLayout {
                    spacing: 12
                    ColumnLayout {
                        spacing: 4
                        FieldLabel { text: I18n.tr("range.from") }
                        AppField {
                            id: fromField
                            implicitWidth: 110
                            mono: true
                            inputMethodHints: Qt.ImhDigitsOnly
                            Accessible.name: I18n.tr("range.from")
                            onTextEdited: dlg.updateSegment()
                        }
                    }
                    ColumnLayout {
                        spacing: 4
                        FieldLabel { text: I18n.tr("range.to") }
                        AppField {
                            id: toField
                            implicitWidth: 110
                            mono: true
                            inputMethodHints: Qt.ImhDigitsOnly
                            Accessible.name: I18n.tr("range.to")
                            onTextEdited: dlg.updateSegment()
                        }
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: Msg.tr(dlg.info.note)
                    wrapMode: Text.Wrap
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontSmall
                    color: Theme.subtle
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                FieldLabel { text: I18n.tr("snippet.code") }
                FieldLabel {
                    Layout.fillWidth: true
                    visible: dlg.info.large === true
                    text: I18n.tr("snippet.largeFileNote")
                    elide: Text.ElideRight
                }
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 120
                radius: Theme.radius
                color: dlg.info.attachment === true || dlg.info.large === true ? Theme.sunken : Theme.panel
                border.width: codeArea.activeFocus ? 2 : 1
                border.color: codeArea.activeFocus ? Theme.accent : Theme.borderStrong

                ScrollView {
                    id: codeScroll
                    anchors.fill: parent
                    anchors.margins: 6
                    visible: dlg.info.large !== true
                    ScrollBar.vertical: AppScrollBar { view: codeScroll }
                    TextArea {
                        id: codeArea
                        objectName: "snippetCode"
                        readOnly: dlg.info.attachment === true || dlg.info.large === true
                        wrapMode: TextArea.NoWrap
                        font.family: Theme.mono
                        font.pixelSize: 13
                        color: Theme.text
                        selectionColor: Theme.accent
                        selectedTextColor: Theme.textOnAccent
                        selectByMouse: true
                        background: null
                        Accessible.name: I18n.tr("snippet.code")
                        onTextChanged: if (dlg.detects && !dlg.variantTouched) detectTimer.restart()
                        // Syntax colors of the chosen language while typing
                        // (timeline.highlightLive); again when the language
                        // or the theme changes. No language: plain text.
                        readonly property string paintKey: (dlg.currentLanguage ? dlg.currentLanguage.id : "")
                                                           + "|" + Theme.dark
                        onPaintKeyChanged: paint()
                        Component.onCompleted: paint()
                        function paint() {
                            timeline.highlightLive(codeArea.textDocument,
                                                   dlg.currentLanguage ? dlg.currentLanguage.id : "",
                                                   Theme.codeColors())
                        }
                    }
                }

                // Large text: only the visible lines are created.
                ListView {
                    id: linesView
                    anchors.fill: parent
                    anchors.margins: 6
                    visible: dlg.info.large === true
                    clip: true
                    model: dlg.info.large === true ? composer.codeLines : null
                    boundsBehavior: Flickable.StopAtBounds
                    reuseItems: true
                    Accessible.name: I18n.tr("snippet.code")
                    ScrollBar.vertical: AppScrollBar {}
                    delegate: Row {
                        id: lineRow
                        required property int number
                        required property string text
                        spacing: 10
                        height: 18
                        Text {
                            width: 56
                            horizontalAlignment: Text.AlignRight
                            text: lineRow.number
                            font.family: Theme.mono
                            font.pixelSize: 12
                            color: Theme.subtle
                        }
                        Text {
                            width: linesView.width - 66
                            text: lineRow.text
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            font.family: Theme.mono
                            font.pixelSize: 13
                            color: Theme.text
                        }
                    }
                }
            }

            Text {
                Layout.fillWidth: true
                visible: text !== ""
                text: Msg.tr(dlg.errorMsg)
                wrapMode: Text.Wrap
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                color: Theme.error
                Accessible.role: Accessible.AlertMessage
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Item { Layout.fillWidth: true }
                AccentButton {
                    outlined: true
                    visible: dlg.info.isNew === false
                    text: I18n.tr("common.remove")
                    onClicked: {
                        composer.removeAttachment(dlg.index)
                        dlg.close()
                    }
                }
                AccentButton {
                    text: dlg.info.isNew === false ? I18n.tr("common.save") : I18n.tr("snippet.add")
                    enabled: dlg.currentLanguage !== null
                    onClicked: dlg.save()
                }
            }
        }
    }
}
