import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../theme"
import "../../components"

// One changed file of a pull request, before and after (Files tab): the
// GitHub patch in one column (Changes) or side by side, or each side as it
// is sent. Real code: the "See obfuscated" button opens the preview with
// both boxes open, as the AI will get them. Data comes from
// composer.pairData / pairLines / pairSplit.
Popup {
    id: dlg
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    padding: 0
    width: Math.min(900, parent.width - 48)
    height: Math.min(640, parent.height - 48)
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    property int index: -1
    property var data: ({ name: "", base: null, head: null })
    // "changes", "split", "base" or "head".
    property string view: "changes"
    readonly property bool both: !!data.base && !!data.head
    readonly property string onlySide: data.base ? "base" : "head"
    readonly property var lines: {
        if (dlg.view === "changes") return composer.pairLines(dlg.data)
        if (dlg.view === "split") return []
        const side = dlg.view === "base" ? dlg.data.base : dlg.data.head
        return (side ? side.code : "").split("\n").map(t => ({ kind: "same", text: t, old: 0, new: 0 }))
    }
    readonly property var rows: dlg.view === "split" ? composer.pairSplit(dlg.data) : []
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

    function show(i) {
        index = i
        data = composer.pairData(i)
        view = both ? "changes" : onlySide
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
            IconButton { iconName: "close"; tip: I18n.tr("common.close"); onClicked: dlg.close() }
        }

        Segmented {
            Layout.leftMargin: 16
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

        SteadyNote {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            text: !dlg.both ? I18n.tr(dlg.onlySide === "head" ? "compare.onlyAdded" : "compare.onlyRemoved")
                : dlg.view === "changes" ? I18n.tr("compare.changesNote")
                : dlg.view === "split" ? I18n.tr("compare.splitNote")
                : I18n.tr(dlg.view === "base" ? "compare.baseNote" : "compare.headNote")
            notes: dlg.both ? ["compare.changesNote", "compare.splitNote", "compare.baseNote",
                               "compare.headNote"].map(key => I18n.tr(key)) : []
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
                visible: dlg.view !== "split"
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
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 16
            Layout.topMargin: 0
            Item { Layout.fillWidth: true }
            AccentButton {
                objectName: "pairSeeObfuscated"
                outlined: true
                iconName: "eye"
                enabled: composer.canSend
                text: I18n.tr("compare.seeObfuscated")
                onClicked: {
                    const i = dlg.index
                    dlg.close()
                    composer.reviewFile(i)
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
