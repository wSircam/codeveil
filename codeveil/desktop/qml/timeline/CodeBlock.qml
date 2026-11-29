import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Code block of a response: name or language, Copy, monospace plain text.
Rectangle {
    id: root
    property string code: ""
    property string lang: ""
    property string name: ""
    property bool copied: false

    readonly property string label: name || lang || I18n.tr("timeline.code")

    color: Theme.sunken
    radius: 8
    implicitHeight: col.implicitHeight + 20

    Timer { id: resetTimer; interval: 1500; onTriggered: root.copied = false }

    ColumnLayout {
        id: col
        x: 12
        y: 10
        width: root.width - 24
        spacing: 6

        RowLayout {
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                text: root.label
                elide: Text.ElideMiddle
                textFormat: Text.PlainText
                font.family: Theme.mono
                font.pixelSize: 11
                color: Theme.subtle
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
