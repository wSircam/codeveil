import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Token usage of the open chat: compact "input / output" figure and a
// popover with the conversation total. Dimmed and disabled without data.
AbstractButton {
    id: root
    readonly property var info: composer.tokens
    readonly property var numbers: composer.tokensPopover

    implicitWidth: row.implicitWidth + 16
    implicitHeight: 28
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    enabled: root.info.enabled === true
    opacity: enabled ? 1 : 0.5
    onClicked: popover.visible ? popover.close() : popover.open()
    onEnabledChanged: if (!enabled) popover.close()

    Accessible.name: I18n.tr("tokens.title")

    background: Rectangle {
        radius: Theme.radius
        color: root.hovered || popover.visible ? Theme.sunken : "transparent"
    }
    contentItem: Item {
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 5
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                name: "chart"
                size: 14
                color: Theme.subtle
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                visible: text !== ""
                // Labeled so "299 / 270" is not read as "used / limit".
                text: root.info.enabled === true
                      ? I18n.tr("tokens.summary", { input: root.info.input, output: root.info.output })
                      : ""
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                color: Theme.subtle
            }
        }
    }

    ToolTip.visible: hovered && !popover.visible
    ToolTip.text: Msg.tr(root.info.title) + Msg.tr(root.info.partialSuffix)
    ToolTip.delay: 600

    Popup {
        id: popover
        y: -height - 6
        x: root.width - width
        padding: 14
        width: 260
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.animMs } }
        background: Rectangle { radius: 8; color: Theme.panel; border.color: Theme.border }
        contentItem: ColumnLayout {
            spacing: 6
            RowLayout {
                Layout.fillWidth: true
                Text {
                    Layout.fillWidth: true
                    text: I18n.tr("tokens.title")
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontBody
                    font.weight: Font.DemiBold
                    color: Theme.text
                }
                IconButton {
                    implicitWidth: 22
                    implicitHeight: 22
                    iconSize: 11
                    iconName: "close"
                    tip: I18n.tr("common.close")
                    onClicked: popover.close()
                }
            }
            Text {
                text: I18n.tr("tokens.conversationTotal")
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                font.weight: Font.Medium
                color: Theme.subtle
            }
            Repeater {
                model: [
                    { k: "tokens.input", v: root.numbers.input || "0" },
                    { k: "tokens.output", v: root.numbers.output || "0" },
                    { k: "tokens.total", v: root.numbers.total || "0" }
                ]
                delegate: RowLayout {
                    id: line
                    required property var modelData
                    Layout.fillWidth: true
                    Text {
                        Layout.fillWidth: true
                        text: I18n.tr(line.modelData.k)
                        font.family: Theme.sans
                        font.pixelSize: Theme.fontBody
                        color: Theme.subtle
                    }
                    Text {
                        text: line.modelData.v
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontBody
                        color: Theme.text
                    }
                }
            }
            Text {
                Layout.fillWidth: true
                visible: root.numbers.partial === true
                text: Msg.tr(root.numbers.partialNote)
                wrapMode: Text.Wrap
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                color: Theme.subtle
            }
        }
    }
}
