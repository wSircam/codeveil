import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// The parts of a request as boxes (header, previous messages, message, the
// pull request request, then one box per file): used by the send preview
// and by the last send in the Review tab, so both look the same.
// `segments` are {key, titleKey, text, open, chars, parts, leaks, name,
// alias, real, side, sideKey, folder}; a file box (key "file:<alias>") is
// titled with its real name, with "-> alias, side, size" under it, and
// turns red with a badge when it holds leaks.
// Only the boxes in `changedKeys` follow `fade` (the card fades them while
// it swaps between the preview and the last send).
ColumnLayout {
    id: root
    spacing: 8
    property var segments: []
    property var changedKeys: []
    property real fade: 1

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

    // Options of the language selector of a file box (the same list as the
    // chat's code blocks); choosing one only changes the colors here.
    readonly property var languageItems: (timeline.blockLanguages || {}).items || []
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
        Collapsible {
            id: seg
            readonly property string modelData: slot.modelData
            readonly property var part: root.find(modelData)
            readonly property real fade: root.changedKeys.indexOf(modelData) >= 0 ? root.fade : 1
            // A file box's language as the user picked it ("" = detected).
            property string pickedLanguage: ""
            readonly property string language: pickedLanguage !== "" ? pickedLanguage
                                                : (part ? part.language || "" : "")
            objectName: "segment_" + modelData
            Layout.fillWidth: true
            visible: part !== null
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
            // not change). No copy button: the sent text is not for copying.
            AppCombo {
                id: languageCombo
                objectName: "segmentLanguage"
                visible: slot.isFile && root.languageItems.length > 0
                Layout.alignment: Qt.AlignRight
                compact: true
                pill: true
                implicitWidth: 150
                implicitHeight: 26
                model: root.languageItems.map(item => Msg.tr(item.label))
                dividers: (timeline.blockLanguages || {}).dividers || []
                currentIndex: root.languageIndex(seg.language)
                Accessible.name: I18n.tr("timeline.blockLanguage")
                onActivated: (i) => {
                    const item = root.languageItems[i]
                    if (item) seg.pickedLanguage = item.language
                }
            }
            Rectangle {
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
                            ? root.highlighted(leakParts) : (seg.part ? seg.part.text : "")
                        // Repaint when the code, its language, its leaks or the
                        // theme change (not on textChanged: painting itself
                        // touches the document and would loop).
                        readonly property string paintKey: code
                            ? seg.language + "|" + Theme.dark + "|" + JSON.stringify(root.leakMarks(leakParts))
                              + "|" + (seg.part ? seg.part.text : "")
                            : ""
                        onPaintKeyChanged: Qt.callLater(paint)
                        Component.onCompleted: Qt.callLater(paint)
                        function paint() {
                            if (!code) return
                            timeline.highlightMarked(segText.textDocument, seg.language,
                                                     Theme.codeColors(), root.leakMarks(leakParts))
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
