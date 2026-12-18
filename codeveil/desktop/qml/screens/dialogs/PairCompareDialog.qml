import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../theme"
import "../../components"

// One file in its window (Files and Review tabs), with two switches:
// Original / Obfuscated (as the AI gets or got it), and for a changed pull
// request file Changes / Side by side / Before / After, which work in both
// modes. A file with one side (new, removed, a snippet) has only the first
// switch. Pending files come from composer.pairData / pairLines /
// pairSplit / pairPreview; sent pull request files from chats.loadPair.
Popup {
    id: dlg
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    padding: 0
    // The size the user dragged (shared by the file windows, kept between
    // runs), or the whole main window when maximized; it always fits.
    readonly property var savedSize: appState.fileWindowSize
    width: appState.fileWindowMaximized ? parent.width - 48
        : Math.min(savedSize[0] > 0 ? savedSize[0] : 900, parent.width - 48)
    height: appState.fileWindowMaximized ? parent.height - 48
        : Math.min(savedSize[1] > 0 ? savedSize[1] : 640, parent.height - 48)
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    property int index: -1
    // A sent pull request file (Files tab "Already sent", Review tab last
    // send): both sides come from the chat (chats.loadPair), one entry per
    // send in `pairVersions`; "sent" is How it was sent.
    property bool sentMode: false
    property string pairKey: ""
    property var pairVersions: []
    property int versionIndex: 0
    property bool pairLoading: false
    property var pairError: null
    property string pairAlias: ""
    property string pairLanguage: ""
    property string pendingView: ""
    // A fix the AI suggests for lines of a sent pull request file: Before
    // is the sent After lines it replaces, After the fix (composer.fixBefore).
    property bool fixMode: false
    property string fixCode: ""
    property var data: ({ name: "", base: null, head: null, plain: false })
    // "real" (Original) or "obf" (Obfuscated: how it will be / was sent).
    property string mode: "real"
    // "changes", "split", "base" or "head" (a one-sided file: its side).
    property string view: "changes"
    // The obfuscated file boxes: from a quiet preview (composer.pairPreview,
    // loaded when Obfuscated opens) or from the sent version.
    property var sentSegments: null
    property var sentError: null
    readonly property bool obf: dlg.mode === "obf"
    readonly property bool sentLoading: dlg.obf && dlg.sentSegments === null && dlg.sentError === null
    onModeChanged: dlg.loadSent()
    function loadSent() {
        if (dlg.sentMode) return
        if (dlg.obf && dlg.sentSegments === null && dlg.index >= 0)
            composer.pairPreview(dlg.index)
    }
    // The obfuscated box of the file and its sides: {alias, sideKey, leaks,
    // language, base: {text, marks} or null, head: ...}.
    readonly property var obfFile: {
        const box = (dlg.sentSegments || [])[0]
        if (!box) return null
        const marks = dlg.leakMarks(box.parts)
        const two = (box.sideTexts || []).length === 2
        const side = (t) => ({ text: t.text, marks: dlg.sideMarks(marks, t) })
        const whole = { text: box.text, marks: marks }
        return {
            alias: box.alias || "", sideKey: box.sideKey || "", leaks: box.leaks || 0,
            language: box.language || "",
            base: two ? side(box.sideTexts[0]) : (dlg.onlySide === "base" ? whole : null),
            head: two ? side(box.sideTexts[1]) : (dlg.onlySide === "head" ? whole : null)
        }
    }
    // The side whose obfuscated text the window shows (Before / After).
    readonly property var obfShown: !dlg.obfFile ? null
        : dlg.view === "base" ? dlg.obfFile.base : dlg.view === "head" ? dlg.obfFile.head : null
    function obfText(side) { return dlg.obfFile && dlg.obfFile[side] ? dlg.obfFile[side].text : "" }
    // The same text for Changes and Side by side: its "@ai base/head,
    // lines" markers become dividers there (composer.textLines/textSplit).
    function obfBody(side) { return dlg.obfText(side) }
    // A sent version as the window shows it: the real code of each side
    // and one box of what travelled (both sides joined, as the AI got them).
    function useVersion(i) {
        const v = dlg.pairVersions[i]
        if (!v) return
        dlg.versionIndex = i
        const side = (x) => x ? { code: x.code, filename: x.filename } : null
        dlg.data = { name: dlg.data.name, base: side(v.base), head: side(v.head), patch: "", plain: false }
        const b = v.base ? v.base.sent : "", h = v.head ? v.head.sent : ""
        const two = !!v.base && !!v.head
        dlg.sentSegments = [{
            alias: dlg.pairAlias, leaks: 0, parts: [], language: dlg.pairLanguage,
            sideKey: two ? "context.sideChanged" : (v.head ? "context.sideAdded" : "context.sideRemoved"),
            text: two ? b + "\n\n" + h : (b || h),
            sideTexts: two ? [{ side: "base", start: 0, text: b }, { side: "head", start: b.length + 2, text: h }] : []
        }]
    }
    // Where a window opens: "sent" (the eye) is Obfuscated on the side with
    // leaks (else After); "base" / "head" / "split" that view of the
    // original; anything else Original on Changes (or its only side).
    function openOn(wanted) {
        dlg.mode = wanted === "sent" ? "obf" : "real"
        if (!dlg.both) { dlg.view = dlg.onlySide; return }
        if (wanted === "base" || wanted === "head" || wanted === "split") { dlg.view = wanted; return }
        if (wanted === "sent") {
            const f = dlg.obfFile
            const leaksIn = (side) => f && f[side] && f[side].marks.length > 0
            dlg.view = leaksIn("base") && !leaksIn("head") ? "base" : "head"
            return
        }
        dlg.view = "changes"
    }
    // A sent pull request file: ids of its blocks ("" for a missing side).
    function showSent(baseId, headId, firstView, fix) {
        fixMode = fix !== undefined
        fixCode = fix || ""
        sentMode = true
        index = -1
        pairKey = baseId + "|" + headId
        pairVersions = []
        pairError = null
        pairLoading = true
        pendingView = firstView || ""
        data = { name: "", base: null, head: null, patch: "", plain: false }
        sentSegments = []
        sentError = null
        mode = "real"
        view = "changes"
        open()
        chats.loadPair(baseId, headId)
    }
    // A suggested fix (an answer's code block with a "//@ai head, lines
    // A-B" first line) for the file whose After side is block headId.
    function showFix(headId, code) {
        showSent("", headId, "changes", code)
    }
    function useFix(result) {
        const versions = result.versions || []
        const last = versions.length ? versions[versions.length - 1].head : null
        const before = last ? composer.fixBefore(last.code, dlg.fixCode) : ""
        dlg.pairVersions = []
        dlg.data = { name: result.name || "", base: before ? { code: before, filename: "" } : null,
                     head: { code: dlg.fixCode, filename: "" }, patch: "", plain: false }
        dlg.mode = "real"
        dlg.view = before ? "changes" : "head"
    }
    Connections {
        target: chats
        function onPairLoaded(key, result) {
            if (key !== dlg.pairKey || !dlg.sentMode) return
            dlg.pairLoading = false
            if (dlg.fixMode) {
                dlg.pairAlias = result.alias || ""
                dlg.pairLanguage = result.language || ""
                dlg.useFix(result)
                return
            }
            dlg.pairAlias = result.alias || ""
            dlg.pairLanguage = result.language || ""
            dlg.data = { name: result.name || "", base: null, head: null, patch: "", plain: false }
            dlg.pairVersions = result.versions || []
            dlg.useVersion(dlg.pairVersions.length - 1)
            dlg.openOn(dlg.pendingView)
        }
        function onPairFailed(key, error) {
            if (key !== dlg.pairKey || !dlg.sentMode) return
            dlg.pairLoading = false
            dlg.pairError = error
        }
    }
    Connections {
        target: composer
        function onPairPreviewReady(i, result) {
            if (i !== dlg.index) return
            dlg.sentError = result.error || null
            dlg.sentSegments = result.error ? [] : (result.segments || [])
            // Opened by the eye: once the leaks are known, show their side.
            if (dlg.pendingView === "sent") { dlg.pendingView = ""; dlg.openOn("sent") }
        }
    }
    // [[start, length]] of the leaks in a box's text, from its parts.
    function leakMarks(parts) {
        const marks = []
        let position = 0
        for (let i = 0; i < (parts || []).length; i++) {
            if (parts[i].leak) marks.push([position, parts[i].text.length])
            position += parts[i].text.length
        }
        return marks
    }
    // The leak marks that fall in one side of a changed file's box, moved
    // to start where that side starts (all of them without a side).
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
    readonly property bool both: !!data.base && !!data.head
    // Original Before / After (or the only side): selectable, with colors.
    readonly property bool realText: !dlg.obf && (dlg.view === "base" || dlg.view === "head")
    readonly property string realShown: !dlg.realText ? ""
        : dlg.view === "base" ? dlg.realBase : dlg.realHead
    readonly property string realLanguage: dlg.pairLanguage
        || (dlg.obfFile ? dlg.obfFile.language : "") || composer.languageForName(dlg.data.name || "")
    property bool copied: false
    Timer { id: pairCopiedTimer; interval: 1500; onTriggered: dlg.copied = false }
    // What Copy takes: the text shown, or the lines of Changes (also for
    // Side by side, as a unified diff).
    function shownText() {
        if (dlg.realText) return dlg.realShown
        if (dlg.obf && (dlg.view === "base" || dlg.view === "head")) return dlg.obfShown ? dlg.obfShown.text : ""
        const diff = dlg.view === "changes" ? dlg.lines
            : dlg.obf ? composer.textLines(dlg.obfBody("base"), dlg.obfBody("head"))
            : dlg.sentMode ? composer.textLines(dlg.realBase, dlg.realHead) : composer.pairLines(dlg.data)
        return diff.filter(l => l.kind !== "marker").map(l => l.text).join("\n")
    }
    readonly property string onlySide: data.base ? "base" : "head"
    readonly property string realBase: dlg.data.base ? dlg.data.base.code : ""
    readonly property string realHead: dlg.data.head ? dlg.data.head.code : ""
    readonly property var lines: {
        // Plain strings to the slots: a JS object would not reach them as a
        // dict. Obfuscated: the diff of the two sides as they travel. A sent
        // file has no GitHub patch: the diff of the two sides sent.
        if (dlg.view === "changes") {
            if (dlg.obf) return composer.textLines(dlg.obfBody("base"), dlg.obfBody("head"))
            return dlg.sentMode ? composer.textLines(dlg.realBase, dlg.realHead) : composer.pairLines(dlg.data)
        }
        if (dlg.view === "split" || dlg.obf) return []
        const side = dlg.view === "base" ? dlg.data.base : dlg.data.head
        return (side ? side.code : "").split("\n").map(t => ({ kind: "same", text: t, old: 0, new: 0 }))
    }
    readonly property var rows: dlg.view !== "split" ? []
        : dlg.obf ? composer.textSplit(dlg.obfBody("base"), dlg.obfBody("head"))
        : dlg.sentMode ? composer.textSplit(dlg.realBase, dlg.realHead)
        : composer.pairSplit(dlg.data)
    // Width of a line number column, from the largest number shown.
    readonly property int numWidth: {
        let top = 0
        for (const l of dlg.lines) top = Math.max(top, l.old || 0, l.new || 0)
        for (const r of dlg.rows) top = Math.max(top, r.left.num || 0, r.right.num || 0)
        return top > 0 ? Math.ceil(numMetrics.advanceWidth("0".repeat(String(top).length))) + 8 : 0
    }

    function lineBg(kind) {
        return kind === "added" ? (Theme.dark ? "#1f3a26" : "#e3f4e6")
             : kind === "removed" ? (Theme.dark ? "#43211f" : "#fbe5e3")
             : kind === "empty" ? (Theme.dark ? "#1b1b1b" : "#f0f0f0")
             : "transparent"
    }
    function lineColor(kind) {
        return kind === "added" ? (Theme.dark ? "#7fd18a" : "#1f7a35")
             : kind === "removed" ? Theme.error
             : kind === "marker" ? Theme.subtle
             : Theme.text
    }

    // A hunk header (@@ ... @@) as a divider between two separate pieces
    // of the file: how many unchanged lines are hidden, and the code
    // GitHub names after the @@.
    function gapText(cell) {
        const parts = []
        if (cell.skipped > 0) parts.push(I18n.tr("compare.gap", { count: cell.skipped }))
        if (cell.context) parts.push(cell.context)
        return parts.length ? parts.join("  \u00b7  ") : "\u22ef"
    }
    component GapDivider: Item {
        id: gap
        property var cell: ({})
        implicitHeight: gapLabel.implicitHeight + 12
        // A blue strip like a hunk header, so it stands apart from the
        // code (gray on gray was hard to see).
        Rectangle {
            anchors.fill: parent
            anchors.topMargin: 3
            anchors.bottomMargin: 3
            color: Theme.dark ? "#1c2c42" : "#ddf4ff"
            border.color: Theme.dark ? "#2f4f78" : "#a8d8f8"
            radius: 3
        }
        Text {
            id: gapLabel
            anchors.verticalCenter: parent.verticalCenter
            x: 8
            width: parent.width - 16
            elide: Text.ElideRight
            textFormat: Text.PlainText
            text: dlg.gapText(gap.cell)
            font.family: Theme.mono
            font.pixelSize: Theme.fontSmall
            color: Theme.dark ? "#a5c8f5" : "#0550ae"
        }
    }

    // Line numbers beside a Before / After text: the file's own numbers
    // (composer.lineNumbers, from the //@ai markers), each at the top of
    // its line as the text wraps.
    component LineGutter: Item {
        id: gutter
        property var edit: null
        property string text: ""
        readonly property var numbers: composer.lineNumbers(gutter.text)
        readonly property var starts: {
            const out = [0]
            for (let i = 0; i < gutter.text.length; i++)
                if (gutter.text.charCodeAt(i) === 10) out.push(i + 1)
            return out
        }
        width: {
            let top = 0
            for (const n of gutter.numbers) top = Math.max(top, n)
            return top > 0 ? Math.ceil(numMetrics.advanceWidth("0".repeat(String(top).length))) + 10 : 0
        }
        height: gutter.edit ? gutter.edit.height : 0
        Repeater {
            model: gutter.edit && gutter.width > 0 ? gutter.starts.length : 0
            Text {
                required property int index
                width: gutter.width
                horizontalAlignment: Text.AlignRight
                rightPadding: 6
                y: {
                    // Follow the layout: width and wrapping change the lines.
                    gutter.edit.contentHeight; gutter.edit.width
                    const at = gutter.starts[index]
                    // The text and the starts update one after the other.
                    return at <= gutter.edit.length ? gutter.edit.positionToRectangle(at).y : 0
                }
                text: gutter.numbers[index] ? String(gutter.numbers[index]) : ""
                font.family: Theme.mono
                font.pixelSize: Theme.fontSmall
                color: Theme.subtle
            }
        }
    }

    // One half of a side by side row: line number and text.
    component SplitCell: Rectangle {
        id: cellBox
        property var cell: ({ kind: "empty", text: "", num: 0 })
        readonly property real textHeight: cellText.implicitHeight
        color: dlg.lineBg(cell.kind)
        Text {
            id: cellNum
            width: dlg.numWidth
            visible: dlg.numWidth > 0
            horizontalAlignment: Text.AlignRight
            rightPadding: 6
            text: cellBox.cell.num ? String(cellBox.cell.num) : ""
            font.family: Theme.mono
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }
        Text {
            id: cellText
            x: cellNum.visible ? cellNum.width + 4 : 4
            width: parent.width - x - 4
            wrapMode: Text.WrapAnywhere
            textFormat: Text.PlainText
            text: cellBox.cell.text
            font.family: Theme.mono
            font.pixelSize: Theme.fontSmall
            color: dlg.lineColor(cellBox.cell.kind)
        }
    }

    FontMetrics {
        id: numMetrics
        font.family: Theme.mono
        font.pixelSize: Theme.fontSmall
    }

    // firstView: "sent" opens How it will be sent; else the real code.
    function show(i, firstView) {
        fixMode = false
        sentMode = false
        pairKey = ""
        pairVersions = []
        pairLoading = false
        pairError = null
        index = i
        data = composer.pairData(i)
        sentSegments = null
        sentError = null
        pendingView = firstView || ""
        openOn(pendingView)
        loadSent()
        open()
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
        ResizeGrips {
            maxWidth: dlg.parent ? dlg.parent.width - 48 : 4000
            maxHeight: dlg.parent ? dlg.parent.height - 48 : 4000
            onResized: (w, h) => {
                appState.fileWindowMaximized = false
                appState.fileWindowSize = [Math.round(w), Math.round(h)]
            }
        }
    }

    contentItem: ColumnLayout {
        spacing: 10

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: false
            Layout.margins: 16
            Layout.bottomMargin: 0
            Text {
                Layout.fillWidth: true
                text: dlg.fixMode && dlg.data.name ? I18n.tr("compare.fixTitle", { name: dlg.data.name })
                                                   : dlg.data.name
                elide: Text.ElideMiddle
                font.family: Theme.mono
                font.pixelSize: 15
                font.weight: Font.DemiBold
                color: Theme.text
            }
            IconButton {
                objectName: "fileWindowMaximize"
                iconName: appState.fileWindowMaximized ? "restore" : "maximize"
                tip: I18n.tr(appState.fileWindowMaximized ? "window.restore" : "window.maximize")
                Accessible.name: tip
                onClicked: appState.fileWindowMaximized = !appState.fileWindowMaximized
            }
            IconButton { iconName: "close"; tip: I18n.tr("common.close"); onClicked: dlg.close() }
        }

        // Versions of a sent file (one per send that changed it).
        Segmented {
            objectName: "pairVersions"
            visible: dlg.sentMode && dlg.pairVersions.length > 1
            Layout.leftMargin: 16
            options: dlg.pairVersions.map((v, i) => ({
                value: String(i),
                label: v.message ? I18n.tr("block.versionMessage", { n: v.n, message: v.message })
                                 : I18n.tr("block.versionShort", { n: v.n }) }))
            current: String(dlg.versionIndex)
            onPicked: (v) => dlg.useVersion(Number(v))
        }
        LoadingLabel {
            visible: dlg.pairLoading
            Layout.leftMargin: 16
            text: I18n.tr("common.loading")
        }
        ErrorText {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            error: dlg.pairError
        }

        RowLayout {
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            // A nested layout fills by default: with both switches hidden (a
            // suggested fix shown alone) it took half the free height.
            Layout.fillHeight: false
            visible: !dlg.pairLoading && !dlg.pairError && (!dlg.fixMode || dlg.both)
            spacing: 12
            // Original or obfuscated (as the AI gets or got it).
            Segmented {
                objectName: "pairModes"
                visible: !dlg.fixMode
                options: [
                    { value: "real", label: I18n.tr("compare.modeReal") },
                    { value: "obf", label: I18n.tr("compare.modeObf") }
                ]
                current: dlg.mode
                onPicked: (v) => dlg.mode = v
            }
            // Which version of a changed file, in either mode.
            Segmented {
                objectName: "pairViews"
                visible: dlg.both
                options: [
                    { value: "changes", label: I18n.tr("compare.changes") },
                    { value: "split", label: I18n.tr("compare.split") },
                    { value: "base", label: I18n.tr("context.sideBase") },
                    { value: "head", label: I18n.tr("context.sideHead") }
                ]
                current: dlg.view
                onPicked: (v) => dlg.view = v
            }
        }

        SteadyNote {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            text: dlg.fixMode ? I18n.tr(dlg.both ? "compare.fixNote" : "compare.fixOnlyNote")
                : dlg.obf ? I18n.tr(dlg.view === "changes" || dlg.view === "split" ? "compare.obfChangesNote"
                                    : dlg.sentMode ? "block.sentNote" : "compare.sentNote")
                : dlg.data.plain ? I18n.tr("compare.codeNote")
                : !dlg.both ? I18n.tr(dlg.onlySide === "head" ? "compare.onlyAdded" : "compare.onlyRemoved")
                : dlg.view === "changes" ? I18n.tr(dlg.sentMode ? "compare.sentChangesNote" : "compare.changesNote")
                : dlg.view === "split" ? I18n.tr("compare.splitNote")
                : I18n.tr(dlg.view === "base" ? "compare.baseNote" : "compare.headNote")
            notes: ["compare.changesNote", "compare.sentChangesNote", "compare.splitNote", "compare.baseNote",
                    "compare.headNote", "compare.codeNote", "compare.onlyAdded", "compare.onlyRemoved",
                    "compare.sentNote", "block.sentNote", "compare.obfChangesNote", "compare.fixNote",
                    "compare.fixOnlyNote"].map(key => I18n.tr(key))
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            radius: Theme.radius
            color: Theme.sunken
            border.color: Theme.border
            clip: true

            ListView {
                id: codeList
                objectName: "pairLines"
                visible: !dlg.sentLoading && dlg.view === "changes"
                anchors.fill: parent
                anchors.margins: 8
                clip: true
                model: dlg.lines
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: AppScrollBar {}
                delegate: Rectangle {
                    id: lineRow
                    required property var modelData
                    readonly property bool numbered: dlg.view === "changes" && dlg.numWidth > 0
                    readonly property bool gap: modelData.kind === "marker" && modelData.skipped !== undefined
                    width: codeList.width - 12
                    implicitHeight: gap ? gapRow.implicitHeight : lineText.implicitHeight
                    color: gap ? "transparent" : dlg.lineBg(modelData.kind)
                    GapDivider {
                        id: gapRow
                        visible: lineRow.gap
                        width: parent.width
                        cell: lineRow.modelData
                    }
                    Row {
                        id: nums
                        visible: lineRow.numbered && !lineRow.gap
                        Repeater {
                            model: [lineRow.modelData.old, lineRow.modelData.new]
                            Text {
                                required property var modelData
                                width: dlg.numWidth
                                horizontalAlignment: Text.AlignRight
                                rightPadding: 6
                                text: modelData ? String(modelData) : ""
                                font.family: Theme.mono
                                font.pixelSize: Theme.fontSmall
                                color: Theme.subtle
                            }
                        }
                    }
                    Text {
                        id: lineText
                        visible: !lineRow.gap
                        x: lineRow.numbered ? nums.implicitWidth + 4 : 0
                        width: parent.width - x
                        wrapMode: Text.WrapAnywhere
                        textFormat: Text.PlainText
                        text: lineRow.modelData.text
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontSmall
                        color: dlg.lineColor(lineRow.modelData.kind)
                    }
                }
            }

            // Side by side: before on the left, after on the right.
            ListView {
                id: splitList
                objectName: "pairSplit"
                visible: !dlg.sentLoading && dlg.view === "split"
                anchors.fill: parent
                anchors.margins: 8
                clip: true
                model: dlg.rows
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: AppScrollBar {}
                delegate: Row {
                    id: splitRow
                    required property var modelData
                    readonly property real half: (splitList.width - 12 - 1) / 2
                    // A hunk header (@@ ... @@) is one line across both sides.
                    readonly property bool header: modelData.left.kind === "marker"
                    readonly property bool gap: header && modelData.left.skipped !== undefined
                    readonly property real cellHeight: gap ? gapCell.implicitHeight
                        : Math.max(leftCell.textHeight, header ? 0 : rightCell.textHeight)
                    width: splitList.width - 12
                    spacing: 1
                    GapDivider {
                        id: gapCell
                        visible: splitRow.gap
                        width: splitRow.width
                        height: splitRow.cellHeight
                        cell: splitRow.modelData.left
                    }
                    SplitCell {
                        id: leftCell
                        visible: !splitRow.gap
                        cell: splitRow.modelData.left
                        width: splitRow.header ? splitRow.width : splitRow.half
                        height: splitRow.cellHeight
                    }
                    SplitCell {
                        id: rightCell
                        visible: !splitRow.header && !splitRow.gap
                        cell: splitRow.modelData.right
                        width: splitRow.half
                        height: splitRow.cellHeight
                    }
                }
            }

            // Original Before / After (or the only side): the real code,
            // selectable, with syntax colors.
            Flickable {
                id: realFlick
                objectName: "pairCode"
                visible: dlg.realText
                anchors.fill: parent
                anchors.margins: 8
                clip: true
                contentWidth: width
                contentHeight: realCode.implicitHeight
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: AppScrollBar {}
                LineGutter {
                    id: realGutter
                    objectName: "pairCodeGutter"
                    edit: realCode
                    text: dlg.realShown
                }
                TextEdit {
                    id: realCode
                    objectName: "pairCodeText"
                    x: realGutter.width
                    width: realFlick.width - 12 - realGutter.width
                    readOnly: true
                    selectByMouse: true
                    textFormat: TextEdit.PlainText
                    text: dlg.realShown
                    wrapMode: TextEdit.Wrap
                    font.family: Theme.mono
                    font.pixelSize: Theme.fontSmall
                    color: Theme.text
                    selectionColor: Theme.accent
                    selectedTextColor: Theme.textOnAccent
                    readonly property string paintKey: dlg.realLanguage + "|" + Theme.dark + "|" + text
                    onPaintKeyChanged: Qt.callLater(paint)
                    Component.onCompleted: Qt.callLater(paint)
                    function paint() {
                        timeline.highlightCode(realCode.textDocument, dlg.realLanguage, Theme.codeColors())
                    }
                }
            }

            // Obfuscated Before / After (or a one-sided file): the text as
            // the AI gets it, syntax colors and leaks marked; loading and
            // errors of the quiet preview show here for every view.
            Flickable {
                id: sentFlick
                objectName: "pairSent"
                visible: dlg.obf && (dlg.sentLoading || !!dlg.sentError
                                     || dlg.view === "base" || dlg.view === "head")
                anchors.fill: parent
                anchors.margins: 8
                clip: true
                contentWidth: width
                contentHeight: sentColumn.implicitHeight
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: AppScrollBar {}
                Column {
                    id: sentColumn
                    width: sentFlick.width - 12
                    spacing: 6
                    LoadingLabel {
                        visible: dlg.sentLoading
                        text: I18n.tr("common.loading")
                    }
                    ErrorText {
                        width: parent.width
                        error: dlg.sentError
                    }
                    Text {
                        visible: !!dlg.obfFile && !dlg.sentLoading
                        text: !dlg.obfFile ? "" : [dlg.obfFile.alias,
                               dlg.obfFile.sideKey ? I18n.tr(dlg.obfFile.sideKey) : "",
                               dlg.obfFile.leaks > 0 ? I18n.tr("preview.leakBadge", { count: dlg.obfFile.leaks }) : ""]
                              .filter(t => t !== "").join(" \u00b7 ")
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontSmall
                        font.weight: Font.DemiBold
                        color: dlg.obfFile && dlg.obfFile.leaks > 0 ? Theme.error : Theme.subtle
                    }
                    Item {
                        visible: !!dlg.obfShown
                        width: parent.width
                        height: sentText.implicitHeight
                        LineGutter {
                            id: sentGutter
                            objectName: "pairSentGutter"
                            edit: sentText
                            text: sentText.text
                        }
                    TextEdit {
                        id: sentText
                        objectName: "pairSentText"
                        visible: !!dlg.obfShown
                        x: sentGutter.width
                        width: parent.width - sentGutter.width
                        readOnly: true
                        selectByMouse: true
                        textFormat: TextEdit.PlainText
                        text: dlg.obfShown ? dlg.obfShown.text : ""
                        wrapMode: TextEdit.Wrap
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontSmall
                        color: Theme.text
                        selectionColor: Theme.accent
                        selectedTextColor: Theme.textOnAccent
                        readonly property var marks: dlg.obfShown ? dlg.obfShown.marks : []
                        readonly property string paintKey: (dlg.obfFile ? dlg.obfFile.language : "") + "|"
                            + Theme.dark + "|" + JSON.stringify(marks) + "|" + text
                        onPaintKeyChanged: Qt.callLater(paint)
                        Component.onCompleted: Qt.callLater(paint)
                        function paint() {
                            timeline.highlightMarked(sentText.textDocument, dlg.obfFile ? dlg.obfFile.language : "",
                                                     Theme.codeColors(), marks)
                        }
                    }
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: false
            Layout.margins: 16
            Layout.topMargin: 0
            Item { Layout.fillWidth: true }
            AccentButton {
                objectName: "pairCopy"
                outlined: true
                visible: !dlg.sentLoading && !dlg.pairLoading
                iconName: dlg.copied ? "check" : "copy"
                text: I18n.tr(dlg.copied ? "common.copied" : "common.copy")
                onClicked: {
                    chats.copyText(dlg.shownText())
                    dlg.copied = true
                    pairCopiedTimer.restart()
                }
            }
            AccentButton {
                outlined: true
                text: I18n.tr("common.close")
                onClicked: dlg.close()
            }
        }
    }
}
