import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Code block of a response: file name, "Language [variant]" selector, Copy
// and the restored code as monospace plain text. The selector's options come
// from timeline.blockLanguages; choosing one restores the block again with
// that language (timeline.setBlockLanguage, stored in the turn). A language
// guessed for the user (single chat language, lexer trial, detected variant)
// shows the "auto" tag; a block restored as plain text because no language
// fit shows a warning. The fold button on the left folds the code away (it
// starts open); folded, the header tells how many lines are hidden.
Rectangle {
    id: root

    // The scrolling timeline this block sits in (for the sticky header).
    readonly property Item scroller: {
        for (let p = root.parent; p; p = p.parent) {
            if (p.contentY !== undefined && p.flicking !== undefined) return p
        }
        return null
    }
    // How far the header is pushed down to stay in view (0: in place).
    readonly property real stick: {
        if (!scroller || root.collapsed) return 0
        const scrolled = scroller.contentY + scroller.height  // re-evaluate on scroll and resize
        const headerTop = root.mapToItem(scroller, 0, col.y).y
        const room = root.height - col.y - headerBox.height - 12
        return headerTop >= 0 || scrolled < 0 ? 0 : Math.max(0, Math.min(-headerTop + 6, room))
    }
    property string code: ""
    property string lang: ""
    property string name: ""
    property bool copied: false
    // Response turn and segment index (-1: no selector).
    property int turn: 0
    property int index: -1
    property string language: ""
    property string variant: ""
    property bool auto: false
    property bool unknown: false
    property bool collapsed: false
    readonly property int lineCount: root.code === "" ? 0 : root.code.split("\n").length
    // A fix for lines of a sent pull request file: the block names the file
    // and starts with "//@ai head, lines A-B" (what the review asks for).
    // Its Before / After button opens the fix next to the lines it replaces.
    readonly property bool fix: root.name !== ""
        && /^\s*(\/\/|#|<!--)@ai head, lines \d+-\d+/.test(root.code)
        && (chats.current.prFiles || []).some(f => f.name === root.name || f.name.endsWith("/" + root.name)
                                                   || root.name.endsWith("/" + f.name))

    readonly property var options: timeline.blockLanguages || ({})
    readonly property var items: root.options.items || []
    readonly property bool selectable: root.index >= 0 && root.items.length > 0
    readonly property int selectedIndex: {
        for (let i = 0; i < root.items.length; i++) {
            const item = root.items[i]
            if (item.language === root.language && item.variant === root.variant)
                return i
        }
        return -1
    }
    readonly property string label: root.selectable ? root.name
                                    : (root.name || root.lang || I18n.tr("timeline.code"))

    color: Theme.sunken
    radius: 8
    implicitHeight: col.implicitHeight + 20

    Timer { id: resetTimer; interval: 1500; onTriggered: root.copied = false }

    // Copy feedback: the block's edge flashes in the accent color and the
    // check pops, so the copy is noticed even out of the corner of the eye.
    Rectangle {
        id: copyFlash
        anchors.fill: parent
        z: 2
        radius: root.radius
        color: Qt.alpha(Theme.accent, 0.06)
        border.width: 2
        border.color: Theme.accent
        opacity: 0
        visible: opacity > 0
    }
    SequentialAnimation {
        id: copyFeedback
        NumberAnimation { target: copyFlash; property: "opacity"; to: 1; duration: Theme.fastMs; easing.type: Theme.ease }
        NumberAnimation { target: copyFlash; property: "opacity"; to: 0; duration: Theme.slowMs; easing.type: Theme.easeExit }
    }
    NumberAnimation {
        id: checkPop
        target: copyIcon
        property: "scale"
        from: 1.6
        to: 1
        duration: Theme.slowMs
        easing.type: Easing.OutBack
    }

    ColumnLayout {
        id: col
        x: 12
        y: 10
        width: root.width - 24
        spacing: 6

        // Header (fold, file name, language, copy). Sticky: while the block
        // is taller than the view and its top has scrolled away, the header
        // stays at the top of the timeline until the block's end reaches it.
        Item {
            id: headerBox
            Layout.fillWidth: true
            implicitHeight: headerRow.implicitHeight
            z: 2
            transform: Translate { y: root.stick }
            Rectangle {
                anchors.fill: parent
                anchors.leftMargin: -12
                anchors.rightMargin: -12
                anchors.topMargin: -8
                anchors.bottomMargin: -6
                color: root.color
                radius: Theme.radius
                visible: root.stick > 0
                border.color: Theme.border
                border.width: root.stick > 0 ? 1 : 0
            }
        RowLayout {
            id: headerRow
            width: parent.width
            spacing: 6
            IconButton {
                id: foldButton
                objectName: "codeFold"
                implicitWidth: 22
                implicitHeight: 22
                iconSize: 12
                iconName: root.collapsed ? "unfoldCode" : "foldCode"
                tip: I18n.tr(root.collapsed ? "timeline.expandCode" : "timeline.collapseCode")
                Accessible.checkable: true
                Accessible.checked: !root.collapsed
                onClicked: root.collapsed = !root.collapsed
            }
            Text {
                visible: text !== ""
                Layout.maximumWidth: Math.max(80, col.width * 0.45)
                text: root.label
                elide: Text.ElideMiddle
                textFormat: Text.PlainText
                font.family: Theme.mono
                font.pixelSize: 11
                color: Theme.subtle
            }
            AppCombo {
                id: languageCombo
                visible: root.selectable
                // Outlined pill with its chevron, so it reads as a dropdown.
                compact: true
                pill: true
                implicitWidth: 150
                implicitHeight: 26
                model: root.items.map(item => Msg.tr(item.label))
                dividers: root.options.dividers || []
                currentIndex: root.selectedIndex
                Accessible.name: I18n.tr("timeline.blockLanguage")
                onActivated: (i) => {
                    const item = root.items[i]
                    if (item && (item.language !== root.language || item.variant !== root.variant))
                        timeline.setBlockLanguage(root.turn, root.index, item.language, item.variant)
                }
            }
            Badge {
                visible: root.selectable && root.auto
                text: I18n.tr("language.auto")
            }
            Item {
                visible: root.selectable && root.unknown
                implicitWidth: 16
                implicitHeight: 16
                Accessible.role: Accessible.StaticText
                Accessible.name: I18n.tr("timeline.blockLanguageUnknown")
                Icon {
                    anchors.centerIn: parent
                    name: "warning"
                    size: 14
                    color: Theme.error
                }
                HoverHandler { id: unknownHover }
                ToolTip.visible: unknownHover.hovered
                ToolTip.text: I18n.tr("timeline.blockLanguageUnknown")
                ToolTip.delay: 300
            }
            Text {
                visible: root.collapsed
                opacity: root.collapsed ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: Theme.animMs; easing.type: Theme.ease } }
                text: I18n.tr("timeline.codeLines", { count: root.lineCount })
                font.family: Theme.sans
                font.pixelSize: 11
                color: Theme.subtle
            }
            Item { Layout.fillWidth: true }
            AbstractButton {
                id: fixButton
                objectName: "codeFixCompare"
                visible: root.fix
                implicitWidth: fixRow.implicitWidth + 14
                implicitHeight: 22
                hoverEnabled: true
                focusPolicy: Qt.TabFocus
                Accessible.name: I18n.tr("timeline.fixCompareTip")
                ToolTip.visible: hovered
                ToolTip.text: I18n.tr("timeline.fixCompareTip")
                ToolTip.delay: 500
                onClicked: appState.openFix(root.name, root.code)
                background: Rectangle {
                    radius: 4
                    color: fixButton.hovered ? Theme.border : "transparent"
                }
                contentItem: Item {
                    Row {
                        id: fixRow
                        anchors.centerIn: parent
                        spacing: 5
                        Icon {
                            anchors.verticalCenter: parent.verticalCenter
                            name: "eye"
                            size: 12
                            color: fixButton.hovered ? Theme.accent : Theme.subtle
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: I18n.tr("timeline.fixCompare")
                            font.family: Theme.sans
                            font.pixelSize: 12
                            color: fixButton.hovered ? Theme.accent : Theme.subtle
                        }
                    }
                }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
            }
            AbstractButton {
                id: copyButton
                implicitWidth: copyRow.implicitWidth + 14
                implicitHeight: 22
                hoverEnabled: true
                focusPolicy: Qt.TabFocus
                Accessible.name: I18n.tr("timeline.copyLabel", { name: root.name || I18n.tr("timeline.code") })
                onClicked: {
                    timeline.copyText(root.code)
                    root.copied = true
                    resetTimer.restart()
                    if (Theme.motion) {
                        copyFeedback.restart()
                        checkPop.restart()
                    }
                }
                background: Rectangle {
                    radius: 4
                    color: copyButton.hovered ? Theme.border : "transparent"
                }
                contentItem: Item {
                    Row {
                        id: copyRow
                        anchors.centerIn: parent
                        spacing: 5
                        Icon {
                            id: copyIcon
                            anchors.verticalCenter: parent.verticalCenter
                            name: root.copied ? "check" : "copy"
                            size: 12
                            color: root.copied ? Theme.accent : Theme.subtle
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: I18n.tr(root.copied ? "common.copied" : "common.copy")
                            font.family: Theme.sans
                            font.pixelSize: 12
                            color: root.copied ? Theme.accent : Theme.subtle
                        }
                    }
                }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
            }
        }

        }

        Item {
            id: codeWrap
            Layout.fillWidth: true
            Layout.topMargin: root.collapsed ? -6 : 0
            implicitHeight: root.collapsed ? 0 : codeText.implicitHeight
            clip: true
            Behavior on implicitHeight { NumberAnimation { duration: Theme.slideMs; easing.type: Theme.ease } }
        TextEdit {
            id: codeText
            // Syntax colors (timeline.highlightCode): again when the language
            // or the theme changes. Fixed values per theme, not Theme colors,
            // which are still fading when the theme flips.
            readonly property string paintKey: root.language + "|" + Theme.dark
            onPaintKeyChanged: paint()
            Component.onCompleted: paint()
            function paint() {
                timeline.highlightCode(codeText.textDocument, root.language, Theme.codeColors())
            }
            width: codeWrap.width
            opacity: root.collapsed ? 0 : 1
            Behavior on opacity { NumberAnimation { duration: Theme.animMs; easing.type: Theme.ease } }
            text: root.code
            textFormat: TextEdit.PlainText
            readOnly: true
            selectByMouse: true
            activeFocusOnPress: false
            // A click leaves the focus where it is (the message box), but a
            // selection takes it, so Ctrl+C copies just the selected part.
            onSelectedTextChanged: if (selectedText !== "" && !activeFocus) forceActiveFocus(Qt.MouseFocusReason)
            wrapMode: TextEdit.WrapAnywhere
            font.family: Theme.mono
            font.pixelSize: 13
            color: Theme.text
            selectionColor: Theme.accent
            selectedTextColor: Theme.textOnAccent
        }
        }
    }
}
