import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../theme"
import "../../components"

// One changed file of a pull request, before and after (Files tab): the
// changes in one column GitHub style, or each side alone. Real code: the
// "See obfuscated" button opens the preview with both boxes open, as the
// AI will get them. Data comes from composer.pairData / pairLines.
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
    // "changes", "base" or "head".
    property string view: "changes"
    readonly property bool both: !!data.base && !!data.head
    readonly property string onlySide: data.base ? "base" : "head"
    readonly property var lines: {
        if (dlg.view === "changes") return composer.pairLines(dlg.data.base, dlg.data.head)
        const side = dlg.view === "base" ? dlg.data.base : dlg.data.head
        return (side ? side.code : "").split("\n").map(t => ({ kind: "same", text: t }))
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
                { value: "base", label: I18n.tr("context.sideBase") },
                { value: "head", label: I18n.tr("context.sideHead") }
            ]
            current: dlg.view
            onPicked: (v) => dlg.view = v
        }

        Text {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            text: !dlg.both ? I18n.tr(dlg.onlySide === "head" ? "compare.onlyAdded" : "compare.onlyRemoved")
                : dlg.view === "changes" ? I18n.tr("compare.changesNote")
                : I18n.tr(dlg.view === "base" ? "compare.baseNote" : "compare.headNote")
            wrapMode: Text.WordWrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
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
                anchors.fill: parent
                anchors.margins: 8
                clip: true
                model: dlg.lines
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: AppScrollBar {}
                delegate: Rectangle {
                    required property var modelData
                    width: codeList.width - 12
                    implicitHeight: lineText.implicitHeight
                    color: modelData.kind === "added" ? (Theme.dark ? "#1f3a26" : "#e3f4e6")
                         : modelData.kind === "removed" ? (Theme.dark ? "#43211f" : "#fbe5e3")
                         : "transparent"
                    Text {
                        id: lineText
                        width: parent.width
                        wrapMode: Text.WrapAnywhere
                        textFormat: Text.PlainText
                        text: modelData.text
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontSmall
                        color: modelData.kind === "added" ? (Theme.dark ? "#7fd18a" : "#1f7a35")
                             : modelData.kind === "removed" ? Theme.error
                             : modelData.kind === "marker" ? Theme.subtle
                             : Theme.text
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
