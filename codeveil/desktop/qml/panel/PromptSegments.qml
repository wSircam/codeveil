import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// The parts of a request (header, previous messages, message, the pull
// request request) as boxes, then the list of its files: used by the send
// preview and by the last send in the Review tab, so both look the same.
// `segments` are {key, titleKey, text, open, chars, parts, leaks, name,
// alias, real, side, sideKey, folder, labels}; a file (key "file:<alias>")
// is one row: its real name, "-> alias, side, size" under it, red with a
// badge when it holds leaks. A click or its eye asks for its window
// (fileOpened), where its code and how it travels are shown.
// Only the boxes in `changedKeys` follow `fade` (the card fades them while
// it swaps between the preview and the last send).
ColumnLayout {
    id: root
    spacing: 8
    property var segments: []
    property var changedKeys: []
    property real fade: 1
    signal fileOpened(var part)

    readonly property var keys: (root.segments || []).map(s => s.key)
    readonly property int fileCount: root.keys.filter(k => k.indexOf("file:") === 0).length

    function find(key) {
        const list = root.segments || []
        for (let i = 0; i < list.length; i++) if (list[i].key === key) return list[i]
        return null
    }

    // The scrolling ancestor of `item` (the panel), or null.
    function outerFlickable(item) {
        for (let p = item.parent; p; p = p.parent) {
            if (p.contentY !== undefined && p.flicking !== undefined) return p
        }
        return null
    }
    // Wheel over a nested text box: it scrolls first, the panel gets the rest.
    function wheelNested(flick, event) {
        const step = event.pixelDelta.y !== 0 ? event.pixelDelta.y : event.angleDelta.y / 120 * 48
        const innerMax = Math.max(0, flick.contentHeight - flick.height)
        const wanted = flick.contentY - step
        const inner = Math.max(0, Math.min(innerMax, wanted))
        let rest = wanted - inner
        flick.contentY = inner
        const outer = root.outerFlickable(flick)
        if (outer && rest !== 0) {
            const outerMax = Math.max(0, outer.contentHeight - outer.height)
            outer.contentY = Math.max(0, Math.min(outerMax, outer.contentY + rest))
        }
        event.accepted = true
    }

    function escapeHtml(text) {
        return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    }

    // Segment text with its leaks highlighted (parts from the bridge).
    function highlighted(parts) {
        let html = ""
        for (let i = 0; i < parts.length; i++) {
            const piece = escapeHtml(parts[i].text)
            html += parts[i].leak
                ? "<span style=\"background-color:" + Theme.leakBg + ";\"><b>" + piece + "</b></span>"
                : piece
        }
        return "<div style=\"white-space:pre-wrap;\">" + html + "</div>"
    }

    // [[start, length]] of the leaks in a segment's text, from its parts.
    function leakMarks(parts) {
        const marks = []
        let position = 0
        for (let i = 0; i < (parts || []).length; i++) {
            const length = parts[i].text.length
            if (parts[i].leak) marks.push([position, length])
            position += length
        }
        return marks
    }

    // The text one side of a changed file shows: "base" or "head" picks that
    // version out of the box's text, anything else is the whole text.
    function sideOf(part, view) {
        if (!part || part.side !== "both" || !part.sideTexts || part.sideTexts.length < 2) return null
        return view === "base" ? part.sideTexts[0] : view === "head" ? part.sideTexts[1] : null
    }

    // The leak marks that fall in one side, moved to start where it starts.
    function sideMarks(marks, side) {
        if (!side) return marks
        const end = side.start + side.text.length
        const moved = []
        for (let i = 0; i < marks.length; i++) {
            const a = Math.max(marks[i][0], side.start)
            const b = Math.min(marks[i][0] + marks[i][1], end)
            if (b > a) moved.push([a - side.start, b - a])
        }
        return moved
    }

    // Options of the language selector of a file box (the same list as the
    // chat's code blocks); choosing one only changes the colors here.
    // Languages only (no variants: here they change nothing), so the
    // selector is as narrow as the longest language name.
    readonly property var languageOptions: {
        const all = (timeline.blockLanguages || {}).items || []
        const cuts = (timeline.blockLanguages || {}).dividers || []
        const items = [], dividers = []
        for (let i = 0; i < all.length; i++) {
            if (cuts.indexOf(i) >= 0 && items.length > 0 && dividers.indexOf(items.length) < 0)
                dividers.push(items.length)
            if (!all[i].variant) items.push(all[i])
        }
        return { items: items, dividers: dividers }
    }
    readonly property var languageItems: languageOptions.items
    function languageIndex(language) {
        for (let i = 0; i < root.languageItems.length; i++)
            if (root.languageItems[i].language === language) return i
        return -1
    }

    function charsText(part) {
        return I18n.tr("preview.chars", { chars: Number(part.chars).toLocaleString(Qt.locale("en_US"), "f", 0) })
    }

    Repeater {
        model: root.keys
        ColumnLayout {
            id: slot
            required property string modelData
            required property int index
            readonly property bool isFile: modelData.indexOf("file:") === 0
            Layout.fillWidth: true
            spacing: 4
        // "Files (n)" over the first file box: the list of files of the message.
        Text {
            visible: slot.isFile && (slot.index === 0 || root.keys[slot.index - 1].indexOf("file:") !== 0)
            Layout.topMargin: 4
            text: I18n.tr("preview.filesTitle", { count: root.fileCount })
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            font.weight: Font.DemiBold
            color: Theme.subtle
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        // A file: one row, its window opens on a click (or Enter / its eye).
        Rectangle {
            id: fileRow
            readonly property var part: slot.isFile ? root.find(slot.modelData) : null
            readonly property bool leaky: !!part && part.leaks > 0
            function open() { if (fileRow.part) root.fileOpened(fileRow.part) }
            objectName: "fileRow_" + slot.modelData
            visible: part !== null
            Layout.fillWidth: true
            implicitHeight: fileColumn.implicitHeight + 12
            opacity: root.changedKeys.indexOf(slot.modelData) >= 0 ? root.fade : 1
            radius: Theme.radius
            color: fileHover.hovered ? Theme.cardHover : Theme.raised
            border.width: activeFocus || leaky ? 2 : 1
            border.color: activeFocus ? Theme.focusRing : leaky ? Theme.error : Theme.border
            activeFocusOnTab: true
            Accessible.role: Accessible.Button
            Accessible.name: fileName.text + " " + fileMeta.text
                             + (leaky ? " " + fileBadge.text : "")
            Accessible.description: I18n.tr("preview.openFile")
            Accessible.onPressAction: fileRow.open()
            Keys.onReturnPressed: fileRow.open()
            Keys.onEnterPressed: fileRow.open()
            Keys.onSpacePressed: fileRow.open()
            HoverHandler { id: fileHover; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: fileRow.open() }
            ToolTip.visible: fileHover.hovered
            ToolTip.text: I18n.tr("preview.openFile")
            ToolTip.delay: 600
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 6
                spacing: 6
                Icon { name: "file"; size: 13; color: fileRow.leaky ? Theme.error : Theme.subtle }
                ColumnLayout {
                    id: fileColumn
                    Layout.fillWidth: true
                    spacing: 1
                    Text {
                        id: fileName
                        Layout.fillWidth: true
                        text: !fileRow.part ? "" : (fileRow.part.real || fileRow.part.alias)
                        textFormat: Text.PlainText
                        elide: Text.ElideMiddle
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontSmall
                        font.weight: Font.DemiBold
                        color: fileRow.leaky ? Theme.error : Theme.text
                    }
                    Text {
                        id: fileMeta
                        Layout.fillWidth: true
                        text: !fileRow.part ? "" : [
                            fileRow.part.real && fileRow.part.real !== fileRow.part.alias
                                ? "\u2192 " + fileRow.part.alias : "",
                            fileRow.part.sideKey ? I18n.tr(fileRow.part.sideKey) : "",
                            root.charsText(fileRow.part)].filter(t => t !== "").join(" \u00b7 ")
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        font.family: Theme.sans
                        font.pixelSize: 11
                        color: Theme.subtle
                    }
                }
                // "2 leaks", red, as the boxes show it.
                Rectangle {
                    objectName: "fileRowLeaks"
                    visible: fileRow.leaky
                    implicitWidth: fileBadge.implicitWidth + 12
                    implicitHeight: fileBadge.implicitHeight + 4
                    radius: height / 2
                    color: Theme.error
                    Text {
                        id: fileBadge
                        anchors.centerIn: parent
                        text: fileRow.leaky ? I18n.tr("preview.leakBadge", { count: fileRow.part.leaks }) : ""
                        font.family: Theme.sans
                        font.pixelSize: 11
                        font.weight: Font.DemiBold
                        color: Theme.textOnAccent
                    }
                }
                IconButton {
                    objectName: "fileRowOpen"
                    implicitWidth: 24
                    implicitHeight: 24
                    iconSize: 13
                    iconName: "eye"
                    tip: I18n.tr("preview.openFile")
                    Accessible.name: tip
                    onClicked: fileRow.open()
                }
            }
        }
        Collapsible {
            id: seg
            readonly property string modelData: slot.modelData
            readonly property var part: root.find(modelData)
            readonly property real fade: root.changedKeys.indexOf(modelData) >= 0 ? root.fade : 1
            // A file box's language as the user picked it: false until
            // picked (the detected one), then its id ("" is Plain text).
            property bool languagePicked: false
            property string pickedLanguage: ""
            readonly property string language: languagePicked ? pickedLanguage
                                                : (part ? part.language || "" : "")
            // A changed file: which version shows ("base", "head" or
            // "split"). Until the user picks, the side with leaks (else After).
            readonly property bool both: part !== null && part.side === "both"
                                         && (part.sideTexts || []).length === 2
            property string pickedView: ""
            readonly property var allMarks: part ? root.leakMarks(part.parts) : []
            readonly property string view: pickedView !== "" ? pickedView
                : both && root.sideMarks(allMarks, root.sideOf(part, "head")).length === 0
                       && root.sideMarks(allMarks, root.sideOf(part, "base")).length > 0 ? "base" : "head"
            readonly property var shownSide: both ? root.sideOf(part, view) : null
            objectName: "segment_" + modelData
            Layout.fillWidth: true
            visible: part !== null && !slot.isFile
            mono: true
            boxed: true
            labelOpacity: seg.fade
            open: part ? part.open : false
            title: !part ? "" : slot.isFile ? (part.real || part.alias) : "<" + I18n.tr(part.titleKey) + ">"
            meta: !part || slot.isFile ? "" : root.charsText(part)
            subtitle: !part || !slot.isFile ? "" : [
                part.real && part.real !== part.alias ? "\u2192 " + part.alias : "",
                part.sideKey ? I18n.tr(part.sideKey) : "",
                root.charsText(part)].filter(t => t !== "").join(" \u00b7 ")
            badge: part && part.leaks > 0 ? I18n.tr("preview.leakBadge", { count: part.leaks }) : ""
            // Language of the code (syntax colors only; what is sent does
            // not change), at the right of the alias line, as wide as the
            // longest language name. No copy button: the sent text is not
            // for copying.
            trailing: [
                AppCombo {
                    id: languageCombo
                    objectName: "segmentLanguage"
                    visible: slot.isFile && root.languageItems.length > 0
                    compact: true
                    pill: true
                    implicitWidth: fitFor(model)
                    implicitHeight: 22
                    model: root.languageItems.map(item => Msg.tr(item.label))
                    dividers: root.languageOptions.dividers
                    currentIndex: root.languageIndex(seg.language)
                    Accessible.name: I18n.tr("timeline.blockLanguage")
                    onActivated: (i) => {
                        const item = root.languageItems[i]
                        if (!item) return
                        seg.pickedLanguage = item.language
                        seg.languagePicked = true
                    }
                }
            ]
            // A changed file holds both of its versions: Before, After or
            // both side by side (obfuscated, as the AI gets them).
            Segmented {
                objectName: "segmentSides"
                visible: seg.both
                options: [
                    { value: "base", label: I18n.tr("context.sideBase") },
                    { value: "head", label: I18n.tr("context.sideHead") },
                    { value: "split", label: I18n.tr("compare.split") }
                ]
                current: seg.view
                onPicked: (v) => seg.pickedView = v
            }
            Rectangle {
                objectName: "segmentSplit"
                visible: seg.both && seg.view === "split"
                Layout.fillWidth: true
                opacity: seg.fade
                Layout.preferredHeight: Math.min(splitFlick.contentHeight + 16, 280)
                color: Theme.sunken
                radius: Theme.radius
                Flickable {
                    id: splitFlick
                    anchors.fill: parent
                    anchors.margins: 8
                    clip: true
                    contentWidth: width
                    contentHeight: splitColumn.implicitHeight
                    boundsBehavior: Flickable.StopAtBounds
                    interactive: false
                    ScrollBar.vertical: AppScrollBar {}
                    WheelHandler {
                        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                        onWheel: (event) => root.wheelNested(splitFlick, event)
                    }
                    Column {
                        id: splitColumn
                        width: splitFlick.width - 10
                        Repeater {
                            model: seg.both && seg.view === "split" ? composer.textSplit(
                                seg.part.sideTexts[0].text, seg.part.sideTexts[1].text) : []
                            Row {
                                id: splitRow
                                required property var modelData
                                readonly property real half: (splitColumn.width - 1) / 2
                                spacing: 1
                                Repeater {
                                    model: [splitRow.modelData.left, splitRow.modelData.right]
                                    Rectangle {
                                        required property var modelData
                                        width: splitRow.half
                                        height: Math.max(leftText.implicitHeight, rightText.implicitHeight)
                                        color: modelData.kind === "added" ? (Theme.dark ? "#1f3a26" : "#e3f4e6")
                                             : modelData.kind === "removed" ? (Theme.dark ? "#43211f" : "#fbe5e3")
                                             : "transparent"
                                        Text {
                                            x: 2
                                            width: parent.width - 4
                                            wrapMode: Text.WrapAnywhere
                                            textFormat: Text.PlainText
                                            text: parent.modelData.text
                                            font.family: Theme.mono
                                            font.pixelSize: Theme.fontSmall
                                            color: parent.modelData.kind === "added" ? (Theme.dark ? "#7fd18a" : "#1f7a35")
                                                 : parent.modelData.kind === "removed" ? Theme.error
                                                 : parent.modelData.kind === "marker" ? Theme.subtle
                                                 : Theme.text
                                        }
                                    }
                                }
                                // Both halves as tall as the taller one.
                                Text { id: leftText; visible: false; width: splitRow.half - 4; wrapMode: Text.WrapAnywhere
                                       font.family: Theme.mono; font.pixelSize: Theme.fontSmall; text: splitRow.modelData.left.text }
                                Text { id: rightText; visible: false; width: splitRow.half - 4; wrapMode: Text.WrapAnywhere
                                       font.family: Theme.mono; font.pixelSize: Theme.fontSmall; text: splitRow.modelData.right.text }
                            }
                        }
                    }
                }
            }
            Rectangle {
                objectName: "segmentCode"
                visible: !(seg.both && seg.view === "split")
                Layout.fillWidth: true
                opacity: seg.fade
                Layout.preferredHeight: Math.min(segFlick.contentHeight + 16, 280)
                color: Theme.sunken
                radius: Theme.radius
                Flickable {
                    id: segFlick
                    anchors.fill: parent
                    anchors.margins: 8
                    clip: true
                    contentWidth: width
                    contentHeight: segText.implicitHeight
                    boundsBehavior: Flickable.StopAtBounds
                    // Nested in the panel's scroll: dragging belongs to the
                    // panel, and the wheel scrolls this text until it reaches
                    // an end, then hands the rest to the panel (no fight).
                    interactive: false
                    ScrollBar.vertical: AppScrollBar {}
                    WheelHandler {
                        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                        onWheel: (event) => root.wheelNested(segFlick, event)
                    }
                    TextEdit {
                        id: segText
                        width: segFlick.width
                        readOnly: true
                        selectByMouse: true
                        readonly property var leakParts: seg.part ? seg.part.parts : []
                        // Code (a file box) is plain text with syntax colors,
                        // its leaks painted by the same highlighter; the
                        // other boxes mark their leaks in rich text.
                        readonly property bool code: slot.isFile
                        textFormat: !code && leakParts.length > 0 ? TextEdit.RichText : TextEdit.PlainText
                        text: !code && leakParts.length > 0
                            ? root.highlighted(leakParts)
                            : seg.shownSide ? seg.shownSide.text : (seg.part ? seg.part.text : "")
                        readonly property var marks: root.sideMarks(seg.allMarks, seg.shownSide)
                        // Repaint when the code, its language, its leaks or the
                        // theme change (not on textChanged: painting itself
                        // touches the document and would loop).
                        readonly property string paintKey: code
                            ? seg.language + "|" + Theme.dark + "|" + JSON.stringify(marks)
                              + "|" + seg.view + "|" + text
                            : ""
                        onPaintKeyChanged: Qt.callLater(paint)
                        Component.onCompleted: Qt.callLater(paint)
                        function paint() {
                            if (!code) return
                            timeline.highlightMarked(segText.textDocument, seg.language,
                                                     Theme.codeColors(), marks)
                        }
                        wrapMode: TextEdit.Wrap
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontSmall
                        color: Theme.text
                        selectionColor: Theme.accent
                        selectedTextColor: Theme.textOnAccent
                    }
                }
            }
        }
        }
    }
}
