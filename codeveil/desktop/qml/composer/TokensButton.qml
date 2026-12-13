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
    readonly property var parts: composer.tokenParts
    // Very narrow box: only the icon; the figures stay in the tooltip and
    // the popover.
    property bool iconOnly: false
    readonly property string summaryText: root.info.enabled === true
        ? I18n.tr("tokens.summary", { input: root.info.input, output: root.info.output }) : ""
    // Width with the figures, whatever iconOnly says (for the layout).
    // Compact figures: arrow down = input (sent), arrow up = output
    // (received); the tooltip and the popover say it in words.
    readonly property real fullWidth: 14 + 5 + (root.info.enabled === true
        ? 12 + 3 + summaryMetrics.advanceWidth(root.info.input) + 8
          + 12 + 3 + summaryMetrics.advanceWidth(root.info.output) : 0) + 16
    FontMetrics { id: summaryMetrics; font.family: Theme.sans; font.pixelSize: Theme.fontSmall }

    implicitWidth: row.implicitWidth + 16
    implicitHeight: 28
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    enabled: root.info.enabled === true
    opacity: enabled ? 1 : 0.5
    onClicked: popover.visible ? popover.close() : popover.open()
    onEnabledChanged: if (!enabled) popover.close()

    Accessible.name: I18n.tr("tokens.title") + (root.summaryText ? ", " + root.summaryText : "")

    background: Rectangle {
        radius: Theme.radius
        color: root.hovered || (popover?.visible ?? false) ? Theme.sunken : "transparent"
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
            Repeater {
                model: root.info.enabled === true && !root.iconOnly
                       ? [["arrowDown", root.info.input], ["arrowUp", root.info.output]] : []
                delegate: Row {
                    required property var modelData
                    required property int index
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 3
                    leftPadding: index > 0 ? 5 : 0
                    Icon {
                        anchors.verticalCenter: parent.verticalCenter
                        name: modelData[0]
                        size: 12
                        color: Theme.subtle
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        objectName: index === 0 ? "tokensInputFigure" : "tokensOutputFigure"
                        text: modelData[1]
                        font.family: Theme.sans
                        font.pixelSize: Theme.fontSmall
                        color: Theme.subtle
                    }
                }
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
        width: 300
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        onAboutToShow: composer.loadTokenParts()
        enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; easing.type: Theme.ease; duration: Theme.animMs } }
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
            // One bar per figure, against the total: input, output and the full total.
            GridLayout {
                Layout.fillWidth: true
                columns: 3
                columnSpacing: 10
                rowSpacing: 8
                Repeater {
                    model: ["tokens.input", "tokens.output", "tokens.total"]
                    delegate: Text {
                        required property var modelData
                        required property int index
                        Layout.row: index
                        Layout.column: 0
                        text: I18n.tr(modelData)
                        font.family: Theme.sans
                        font.pixelSize: Theme.fontBody
                        color: Theme.subtle
                    }
                }
                Repeater {
                    model: [root.numbers.inputShare || 0, root.numbers.outputShare || 0,
                            root.numbers.total ? 1 : 0]
                    delegate: Rectangle {
                        id: track
                        required property var modelData
                        required property int index
                        Layout.row: index
                        Layout.column: 1
                        Layout.fillWidth: true
                        Layout.preferredWidth: 110
                        height: 6
                        radius: 3
                        color: Theme.sunken
                        objectName: "tokensBar" + index
                        Rectangle {
                            height: parent.height
                            radius: parent.radius
                            // A non-zero figure always shows a sliver.
                            width: track.modelData > 0
                                   ? Math.max(radius * 2, parent.width * track.modelData) : 0
                            color: track.index === 0 ? Theme.accent
                                 : track.index === 1 ? Theme.focusRing : Theme.subtle
                            Behavior on width {
                                NumberAnimation { duration: Theme.animMs; easing.type: Easing.OutCubic }
                            }
                        }
                    }
                }
                Repeater {
                    model: [root.numbers.input || "0", root.numbers.output || "0",
                            root.numbers.total || "0"]
                    delegate: Text {
                        required property var modelData
                        required property int index
                        Layout.row: index
                        Layout.column: 2
                        Layout.alignment: Qt.AlignRight
                        text: modelData
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontBody
                        color: Theme.text
                    }
                }
            }
            // Last request split by part (estimated): header, history, files,
            // snippets and the message, scaled to the input the answer reported.
            Rectangle {
                Layout.fillWidth: true
                Layout.topMargin: 4
                visible: !!root.parts
                implicitHeight: 1
                color: Theme.border
            }
            Text {
                objectName: "tokensLastRequest"
                visible: !!root.parts
                text: I18n.tr("tokens.lastRequest")
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                font.weight: Font.Medium
                color: Theme.subtle
            }
            GridLayout {
                Layout.fillWidth: true
                visible: !!root.parts
                columns: 3
                columnSpacing: 10
                rowSpacing: 6
                Repeater {
                    model: root.parts ? root.parts.rows : []
                    delegate: Text {
                        required property var modelData
                        required property int index
                        Layout.row: index
                        Layout.column: 0
                        text: I18n.tr("tokens.part." + modelData.key)
                        font.family: Theme.sans
                        font.pixelSize: Theme.fontSmall
                        color: Theme.subtle
                    }
                }
                Repeater {
                    model: root.parts ? root.parts.rows : []
                    delegate: Rectangle {
                        id: partTrack
                        required property var modelData
                        required property int index
                        Layout.row: index
                        Layout.column: 1
                        Layout.fillWidth: true
                        Layout.preferredWidth: 110
                        height: 4
                        radius: 2
                        color: Theme.sunken
                        Rectangle {
                            height: parent.height
                            radius: parent.radius
                            width: partTrack.modelData.share > 0
                                   ? Math.max(radius * 2, parent.width * partTrack.modelData.share) : 0
                            color: Theme.accent
                            opacity: 0.75
                            Behavior on width {
                                NumberAnimation { duration: Theme.animMs; easing.type: Easing.OutCubic }
                            }
                        }
                    }
                }
                Repeater {
                    model: root.parts ? root.parts.rows : []
                    delegate: Text {
                        required property var modelData
                        required property int index
                        Layout.row: index
                        Layout.column: 2
                        Layout.alignment: Qt.AlignRight
                        text: "~" + modelData.tokens
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontSmall
                        color: Theme.text
                    }
                }
            }
            Text {
                Layout.fillWidth: true
                visible: !!root.parts
                text: !root.parts ? ""
                      : I18n.tr(root.parts.measured ? "tokens.estimateNote" : "tokens.estimateNoReport")
                wrapMode: Text.Wrap
                font.family: Theme.sans
                font.pixelSize: 11
                color: Theme.subtle
            }
            // Everything the chat spent, also the answers an edit removed.
            Rectangle {
                Layout.fillWidth: true
                visible: !!root.numbers.spent
                implicitHeight: 1
                color: Theme.border
            }
            Text {
                Layout.fillWidth: true
                objectName: "tokensSpent"
                visible: !!root.numbers.spent
                text: I18n.tr("tokens.spentTitle")
                wrapMode: Text.Wrap
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                font.weight: Font.Medium
                color: Theme.subtle
            }
            GridLayout {
                Layout.fillWidth: true
                visible: !!root.numbers.spent
                columns: 2
                columnSpacing: 10
                rowSpacing: 4
                Repeater {
                    model: root.numbers.spent
                           ? [["tokens.input", root.numbers.spent.input],
                              ["tokens.output", root.numbers.spent.output],
                              ["tokens.total", root.numbers.spent.total]] : []
                    delegate: Text {
                        required property var modelData
                        required property int index
                        Layout.row: index
                        Layout.column: 0
                        Layout.fillWidth: true
                        text: I18n.tr(modelData[0])
                        font.family: Theme.sans
                        font.pixelSize: Theme.fontSmall
                        color: Theme.subtle
                    }
                }
                Repeater {
                    model: root.numbers.spent
                           ? [root.numbers.spent.input, root.numbers.spent.output, root.numbers.spent.total] : []
                    delegate: Text {
                        required property var modelData
                        required property int index
                        Layout.row: index
                        Layout.column: 1
                        Layout.alignment: Qt.AlignRight
                        text: modelData
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontSmall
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
