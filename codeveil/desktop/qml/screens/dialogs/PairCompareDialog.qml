import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../theme"
import "../../components"

// One changed file of a pull request, before and after (Files tab): the
// GitHub patch in one column (Changes) or side by side, or each side as it
// is sent (real code), and "How it will be sent": the file obfuscated, as
// the AI will get it (the eye of the Files tab opens it there, like "How it
// was sent" of a sent file). Any other pending snippet (plain) shows its
// real code and How it will be sent. Data comes from composer.pairData /
// pairLines / pairSplit / pairPreview.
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
    property var data: ({ name: "", base: null, head: null, plain: false })
    // "changes", "split", "base", "head" or "sent" (obfuscated).
    property string view: "changes"
    // "How it will be sent": the file boxes of a quiet preview
    // (composer.pairPreview), loaded when that view opens.
    property var sentSegments: null
    property var sentError: null
    readonly property bool sentLoading: dlg.view === "sent" && dlg.sentSegments === null
                                        && dlg.sentError === null
    onViewChanged: dlg.loadSent()
    function loadSent() {
        if (dlg.sentMode) return
        if (dlg.view === "sent" && dlg.sentSegments === null && dlg.index >= 0)
            composer.pairPreview(dlg.index)
    }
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
    function firstViewFor(wanted) {
        if (wanted === "sent") return "sent"
        if (dlg.both) return wanted === "base" || wanted === "head" || wanted === "split" ? wanted : "changes"
        return dlg.onlySide
    }
    // A sent pull request file: ids of its blocks ("" for a missing side).
    function showSent(baseId, headId, firstView) {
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
        view = "code"
        open()
        chats.loadPair(baseId, headId)
    }
    Connections {
        target: chats
        function onPairLoaded(key, result) {
            if (key !== dlg.pairKey || !dlg.sentMode) return
            dlg.pairLoading = false
            dlg.pairAlias = result.alias || ""
            dlg.pairLanguage = result.language || ""
            dlg.data = { name: result.name || "", base: null, head: null, patch: "", plain: false }
            dlg.pairVersions = result.versions || []
            dlg.useVersion(dlg.pairVersions.length - 1)
            dlg.view = dlg.firstViewFor(dlg.pendingView)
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
    readonly property string onlySide: data.base ? "base" : "head"
    readonly property var lines: {
        // A sent file has no GitHub patch: the diff of the two sides sent
        // (plain strings: a JS object would not reach the slot as a dict).
        if (dlg.view === "changes") return dlg.sentMode
            ? composer.textLines(dlg.data.base ? dlg.data.base.code : "", dlg.data.head ? dlg.data.head.code : "")
            : composer.pairLines(dlg.data)
        if (dlg.view === "split" || dlg.view === "sent" || dlg.view === "code") return []
        const side = dlg.view === "base" ? dlg.data.base : dlg.data.head
        return (side ? side.code : "").split("\n").map(t => ({ kind: "same", text: t, old: 0, new: 0 }))
    }
    readonly property var rows: dlg.view !== "split" ? []
        : dlg.sentMode ? composer.textSplit(dlg.data.base ? dlg.data.base.code : "", dlg.data.head ? dlg.data.head.code : "")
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
        sentMode = false
        pairKey = ""
        pairVersions = []
        pairLoading = false
        pairError = null
        index = i
        data = composer.pairData(i)
        sentSegments = null
        sentError = null
        view = firstView === "sent" ? "sent" : (both ? "changes" : onlySide)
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
            Layout.margins: 16
            Layout.bottomMargin: 0
            Text {
                Layout.fillWidth: true
                text: dlg.data.name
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

        Segmented {
            objectName: "pairViews"
            visible: !dlg.pairLoading && !dlg.pairError
            Layout.leftMargin: 16
            options: (dlg.both ? [
                { value: "changes", label: I18n.tr("compare.changes") },
                { value: "split", label: I18n.tr("compare.split") },
                { value: "base", label: I18n.tr("context.sideBase") },
                { value: "head", label: I18n.tr("context.sideHead") }
            ] : [
                { value: dlg.onlySide, label: I18n.tr("compare.code") }
            ]).concat([{ value: "sent", label: I18n.tr(dlg.sentMode ? "block.viewSent" : "compare.sent") }])
            current: dlg.view
            onPicked: (v) => dlg.view = v
        }

        SteadyNote {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            text: dlg.view === "sent" ? I18n.tr(dlg.sentMode ? "block.sentNote" : "compare.sentNote")
                : dlg.data.plain ? I18n.tr("compare.codeNote")
                : !dlg.both ? I18n.tr(dlg.onlySide === "head" ? "compare.onlyAdded" : "compare.onlyRemoved")
                : dlg.view === "changes" ? I18n.tr(dlg.sentMode ? "compare.sentChangesNote" : "compare.changesNote")
                : dlg.view === "split" ? I18n.tr("compare.splitNote")
                : I18n.tr(dlg.view === "base" ? "compare.baseNote" : "compare.headNote")
            notes: (dlg.both ? ["compare.changesNote", "compare.sentChangesNote", "compare.splitNote", "compare.baseNote",
                                "compare.headNote"]
                             : dlg.data.plain ? ["compare.codeNote"]
                             : ["compare.onlyAdded", "compare.onlyRemoved"])
                   .concat(["compare.sentNote", "block.sentNote"]).map(key => I18n.tr(key))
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
                visible: dlg.view !== "split" && dlg.view !== "sent"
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
                    width: codeList.width - 12
                    implicitHeight: lineText.implicitHeight
                    color: dlg.lineBg(modelData.kind)
                    Row {
                        id: nums
                        visible: lineRow.numbered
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
                visible: dlg.view === "split"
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
                    readonly property real cellHeight: Math.max(leftCell.textHeight,
                                                                header ? 0 : rightCell.textHeight)
                    width: splitList.width - 12
                    spacing: 1
                    SplitCell {
                        id: leftCell
                        cell: splitRow.modelData.left
                        width: splitRow.header ? splitRow.width : splitRow.half
                        height: splitRow.cellHeight
                    }
                    SplitCell {
                        id: rightCell
                        visible: !splitRow.header
                        cell: splitRow.modelData.right
                        width: splitRow.half
                        height: splitRow.cellHeight
                    }
                }
            }

            // How it will be sent: each box of the file, obfuscated, with
            // syntax colors and its leaks marked (as in the Review tab).
            Flickable {
                id: sentFlick
                objectName: "pairSent"
                visible: dlg.view === "sent"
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
                    spacing: 10
                    LoadingLabel {
                        visible: dlg.sentLoading
                        text: I18n.tr("common.loading")
                    }
                    ErrorText {
                        width: parent.width
                        error: dlg.sentError
                    }
                    Repeater {
                        model: dlg.view === "sent" && dlg.sentSegments ? dlg.sentSegments : []
                        Column {
                            id: sentBox
                            required property var modelData
                            // A changed file travels with both versions in one
                            // box: Before, After or both side by side. Until
                            // picked, the side with leaks (else After).
                            readonly property bool both: (modelData.sideTexts || []).length === 2
                            readonly property var allMarks: dlg.leakMarks(modelData.parts)
                            property string pickedView: ""
                            readonly property string view: pickedView !== "" ? pickedView
                                : both && dlg.sideMarks(allMarks, modelData.sideTexts[1]).length === 0
                                       && dlg.sideMarks(allMarks, modelData.sideTexts[0]).length > 0
                                  ? "base" : "head"
                            readonly property var shownSide: !both ? null
                                : view === "base" ? modelData.sideTexts[0]
                                : view === "head" ? modelData.sideTexts[1] : null
                            width: sentColumn.width
                            spacing: 6
                            Text {
                                text: [sentBox.modelData.alias,
                                       sentBox.modelData.sideKey ? I18n.tr(sentBox.modelData.sideKey) : "",
                                       sentBox.modelData.leaks > 0
                                           ? I18n.tr("preview.leakBadge", { count: sentBox.modelData.leaks }) : ""]
                                      .filter(t => t !== "").join(" \u00b7 ")
                                font.family: Theme.mono
                                font.pixelSize: Theme.fontSmall
                                font.weight: Font.DemiBold
                                color: sentBox.modelData.leaks > 0 ? Theme.error : Theme.subtle
                            }
                            Segmented {
                                objectName: "sentSides"
                                visible: sentBox.both
                                options: [
                                    { value: "base", label: I18n.tr("context.sideBase") },
                                    { value: "head", label: I18n.tr("context.sideHead") },
                                    { value: "split", label: I18n.tr("compare.split") }
                                ]
                                current: sentBox.view
                                onPicked: (v) => sentBox.pickedView = v
                            }
                            // Side by side, obfuscated, as the AI gets both.
                            Column {
                                objectName: "sentSplit"
                                visible: sentBox.both && sentBox.view === "split"
                                width: parent.width
                                Repeater {
                                    model: sentBox.both && sentBox.view === "split" ? composer.textSplit(
                                        sentBox.modelData.sideTexts[0].text, sentBox.modelData.sideTexts[1].text) : []
                                    Row {
                                        id: sentSplitRow
                                        required property var modelData
                                        readonly property real half: (sentBox.width - 1) / 2
                                        readonly property real cellHeight: Math.max(sentLeft.textHeight, sentRight.textHeight)
                                        spacing: 1
                                        SplitCell { id: sentLeft; cell: sentSplitRow.modelData.left
                                                    width: sentSplitRow.half; height: sentSplitRow.cellHeight }
                                        SplitCell { id: sentRight; cell: sentSplitRow.modelData.right
                                                    width: sentSplitRow.half; height: sentSplitRow.cellHeight }
                                    }
                                }
                            }
                            TextEdit {
                                id: sentText
                                visible: !(sentBox.both && sentBox.view === "split")
                                width: parent.width
                                readOnly: true
                                selectByMouse: true
                                textFormat: TextEdit.PlainText
                                text: sentBox.shownSide ? sentBox.shownSide.text : sentBox.modelData.text
                                wrapMode: TextEdit.Wrap
                                font.family: Theme.mono
                                font.pixelSize: Theme.fontSmall
                                color: Theme.text
                                selectionColor: Theme.accent
                                selectedTextColor: Theme.textOnAccent
                                readonly property var marks: dlg.sideMarks(sentBox.allMarks, sentBox.shownSide)
                                readonly property string paintKey: sentBox.modelData.language + "|" + Theme.dark
                                                                   + "|" + JSON.stringify(marks) + "|" + text
                                onPaintKeyChanged: Qt.callLater(paint)
                                Component.onCompleted: Qt.callLater(paint)
                                function paint() {
                                    timeline.highlightMarked(sentText.textDocument, sentBox.modelData.language,
                                                             Theme.codeColors(), marks)
                                }
                            }
                        }
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 16
            Layout.topMargin: 0
            Item { Layout.fillWidth: true }
            AccentButton {
                outlined: true
                text: I18n.tr("common.close")
                onClicked: dlg.close()
            }
        }
    }
}
