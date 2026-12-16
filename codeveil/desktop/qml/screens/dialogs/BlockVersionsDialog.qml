import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../theme"
import "../../components"

// Versions of one chat fragment: real code, changes from the previous one, or the
// obfuscated text as it was sent. Data comes from chats.loadBlock.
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
        : Math.min(savedSize[0] > 0 ? savedSize[0] : 820, parent.width - 48)
    height: appState.fileWindowMaximized ? parent.height - 48
        : Math.min(savedSize[1] > 0 ? savedSize[1] : 600, parent.height - 48)
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    property string blockName: ""
    // Fragment being loaded: answers for any other fragment (an earlier request) are ignored.
    property string blockId: ""
    property var data: null
    property var error: null
    property bool loading: false
    property int index: 0
    property string view: "code"
    property bool copied: false

    readonly property var versions: data ? data.versions : []
    readonly property var current: versions.length > 0 ? versions[Math.min(index, versions.length - 1)] : null
    readonly property bool hasChanges: !!(current && current.changes)
    readonly property string effectiveView: (view === "changes" && !hasChanges) ? "code" : view
    readonly property var lines: current ? chats.blockLines(current, effectiveView) : []
    readonly property string note: !current ? I18n.tr("block.noVersions")
        : effectiveView === "sent" ? I18n.tr("block.sentNote")
        : effectiveView === "changes" ? I18n.tr("block.changesNote")
        : (!hasChanges && versions.length > 1 ? I18n.tr("block.firstVersionNote") : "")

    function show(id, name) { showView(id, name, "code") }
    // firstView: "code", "changes" or "sent" (the obfuscated text).
    function showView(id, name, firstView) {
        blockId = id
        blockName = name
        data = null
        error = null
        loading = true
        index = 0
        view = firstView || "code"
        copied = false
        open()
        chats.loadBlock(id)
    }
    function versionLabel(version) {
        return version.message ? I18n.tr("block.versionMessage", { n: version.n, message: version.message })
                               : I18n.tr("block.versionShort", { n: version.n })
    }

    // Only the answer to the pending request applies. Do not test `opened` here: it stays
    // false while the enter transition runs, and a fast load answers before it ends.
    function pending(id) {
        return dlg.visible && dlg.loading && id === dlg.blockId
    }

    Connections {
        target: chats
        function onBlockLoaded(id, view) {
            if (!dlg.pending(id)) return
            dlg.data = view
            dlg.loading = false
            dlg.index = Math.max(0, view.versions.length - 1)
        }
        function onBlockFailed(id, err) {
            if (!dlg.pending(id)) return
            dlg.loading = false
            dlg.error = err
        }
    }

    Timer { id: copiedTimer; interval: 1500; onTriggered: dlg.copied = false }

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
                text: dlg.blockName
                elide: Text.ElideRight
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

        // Version buttons
        Flow {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            spacing: 6
            visible: dlg.versions.length > 0
            Repeater {
                model: dlg.versions
                delegate: Rectangle {
                    id: vbtn
                    required property var modelData
                    required property int index
                    readonly property bool on: dlg.index === index
                    width: vlabel.implicitWidth + 20
                    height: 26
                    radius: Theme.radius
                    color: on ? Theme.accentSoft : (vhover.hovered ? Theme.sunken : "transparent")
                    border.width: activeFocus ? 2 : 1
                    border.color: activeFocus ? Theme.focusRing : (on ? Theme.accent : Theme.border)
                    activeFocusOnTab: true
                    Accessible.role: Accessible.RadioButton
                    Accessible.name: dlg.versionLabel(vbtn.modelData)
                    Accessible.checkable: true
                    Accessible.checked: vbtn.on
                    Accessible.onPressAction: dlg.index = vbtn.index
                    Keys.onReturnPressed: dlg.index = vbtn.index
                    Keys.onEnterPressed: dlg.index = vbtn.index
                    Keys.onSpacePressed: dlg.index = vbtn.index
                    HoverHandler { id: vhover; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: dlg.index = vbtn.index }
                    Text {
                        id: vlabel
                        anchors.centerIn: parent
                        text: dlg.versionLabel(vbtn.modelData)
                        font.family: Theme.sans
                        font.pixelSize: Theme.fontSmall
                        color: vbtn.on ? Theme.accent : Theme.text
                    }
                }
            }
        }

        // View selector
        Segmented {
            Layout.leftMargin: 16
            visible: dlg.current !== null
            objectName: "blockViews"
            // Changes (against the previous version) last, and only when
            // there is a previous version to compare with.
            options: [
                { value: "code", label: I18n.tr("block.viewCode") },
                { value: "sent", label: I18n.tr("block.viewSent") }
            ].concat(dlg.hasChanges ? [{ value: "changes", label: I18n.tr("block.viewChanges") }] : [])
            current: dlg.effectiveView
            onPicked: (v) => { if (v !== "changes" || dlg.hasChanges) dlg.view = v }
        }

        // The note and the loading line share one slot, as tall as the
        // tallest note: switching views does not move the code below.
        Item {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            visible: dlg.current !== null || dlg.loading || dlg.note !== ""
            implicitHeight: Math.max(noteLine.implicitHeight, loadingLine.visible ? loadingLine.implicitHeight : 0)
            SteadyNote {
                id: noteLine
                objectName: "blockNote"
                width: parent.width
                visible: !dlg.loading
                text: dlg.note
                notes: dlg.current === null ? [] : ["block.sentNote", "block.changesNote",
                                                   "block.firstVersionNote"].map(key => I18n.tr(key))
            }
            LoadingLabel {
                id: loadingLine
                visible: dlg.loading
                text: I18n.tr("common.loading")
            }
        }
        ErrorText {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            error: dlg.error
        }

        // Code
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            visible: dlg.current !== null
            radius: Theme.radius
            color: Theme.sunken
            border.color: Theme.border
            clip: true

            // Code and How it was sent: one selectable text with syntax
            // colors (as in the chat). Changes keeps its colored lines.
            Flickable {
                id: codeFlick
                objectName: "blockCodeText"
                visible: dlg.effectiveView !== "changes"
                anchors.fill: parent
                anchors.margins: 8
                clip: true
                contentWidth: width
                contentHeight: codeText.implicitHeight
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: AppScrollBar {}
                TextEdit {
                    id: codeText
                    width: codeFlick.width - 12
                    readOnly: true
                    selectByMouse: true
                    textFormat: TextEdit.PlainText
                    text: dlg.current && dlg.effectiveView !== "changes"
                          ? chats.blockViewText(dlg.current, dlg.effectiveView) : ""
                    wrapMode: TextEdit.Wrap
                    font.family: Theme.mono
                    font.pixelSize: Theme.fontSmall
                    color: Theme.text
                    selectionColor: Theme.accent
                    selectedTextColor: Theme.textOnAccent
                    readonly property string language: dlg.data && dlg.data.language ? dlg.data.language : ""
                    readonly property string paintKey: language + "|" + Theme.dark + "|" + text
                    onPaintKeyChanged: Qt.callLater(paint)
                    Component.onCompleted: Qt.callLater(paint)
                    function paint() {
                        timeline.highlightCode(codeText.textDocument, language, Theme.codeColors())
                    }
                }
            }

            ListView {
                id: codeList
                visible: dlg.effectiveView === "changes"
                anchors.fill: parent
                anchors.margins: 8
                clip: true
                model: dlg.lines
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: AppScrollBar {}
                delegate: Text {
                    required property var modelData
                    width: codeList.width - 12
                    wrapMode: Text.WrapAnywhere
                    textFormat: Text.PlainText
                    text: modelData.kind === "skip"
                          ? modelData.text + I18n.tr("server.unchangedLines", { count: modelData.count })
                          : modelData.text
                    font.family: Theme.mono
                    font.pixelSize: Theme.fontSmall
                    color: modelData.kind === "added" ? (Theme.dark ? "#7fd18a" : "#1f7a35")
                         : modelData.kind === "removed" ? Theme.error
                         : modelData.kind === "skip" ? Theme.subtle
                         : Theme.text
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
                visible: dlg.current !== null
                iconName: dlg.copied ? "check" : "copy"
                text: I18n.tr(dlg.copied ? "common.copied" : "common.copy")
                onClicked: {
                    chats.copyText(chats.blockViewText(dlg.current, dlg.effectiveView))
                    dlg.copied = true
                    copiedTimer.restart()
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
