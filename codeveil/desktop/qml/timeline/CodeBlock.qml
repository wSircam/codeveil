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
// fit shows a warning.
Rectangle {
    id: root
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

        RowLayout {
            Layout.fillWidth: true
            spacing: 6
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
                compact: true
                implicitWidth: 150
                implicitHeight: 24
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
            Item { Layout.fillWidth: true }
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

        TextEdit {
            Layout.fillWidth: true
            text: root.code
            textFormat: TextEdit.PlainText
            readOnly: true
            selectByMouse: true
            activeFocusOnPress: false
            wrapMode: TextEdit.WrapAnywhere
            font.family: Theme.mono
            font.pixelSize: 13
            color: Theme.text
            selectionColor: Theme.accent
            selectedTextColor: Theme.textOnAccent
        }
    }
}
