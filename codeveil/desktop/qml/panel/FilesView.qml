import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Files tab of the Context panel: what the next send will carry ("To send",
// the composer attachments) and the fragments this chat already sent. The
// remove buttons sit on the left so several rows can be removed without
// moving the mouse; a click on a row opens it in the snippet dialog.
ColumnLayout {
    id: root
    spacing: 12
    signal sentClicked(string blockId, string name)

    readonly property var blocks: chats.current.blocks || []

    Card {
        Layout.fillWidth: true
        objectName: "contextToSend"

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Text {
                Layout.fillWidth: true
                text: I18n.tr("context.toSend")
                font.family: Theme.sans
                font.pixelSize: 14
                font.weight: Font.DemiBold
                color: Theme.text
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            AccentButton {
                objectName: "contextRemoveAll"
                outlined: true
                implicitHeight: 28
                visible: composer.attachments.count > 0
                enabled: composer.inputEnabled
                text: I18n.tr("context.removeAll")
                Accessible.name: I18n.tr("context.removeAllLabel")
                onClicked: composer.clearAttachments()
            }
        }

        Text {
            Layout.fillWidth: true
            visible: composer.attachments.count === 0
            text: I18n.tr("context.nothingToSend")
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }

        Repeater {
            model: composer.attachments
            delegate: Rectangle {
                id: row
                required property int index
                required property string name
                required property string kind
                required property string range
                required property var detail
                required property var pill
                required property bool auto
                readonly property bool openable: kind !== "image" && composer.inputEnabled
                readonly property string label: kind === "image" ? name : Msg.tr(pill)
                readonly property string detailText: {
                    const lines = Msg.tr(row.detail)
                    return row.range !== "" ? row.range + " (" + lines + ")" : lines
                }

                Layout.fillWidth: true
                implicitHeight: 32
                radius: Theme.radius
                color: rowHover.hovered && row.openable ? Theme.sunken : "transparent"
                border.width: activeFocus ? 2 : 0
                border.color: Theme.focusRing
                Behavior on color { ColorAnimation { easing.type: Easing.OutCubic; duration: Theme.fastMs } }

                activeFocusOnTab: row.openable
                Keys.onReturnPressed: if (row.openable) composer.openAttachment(row.index)
                Keys.onEnterPressed: if (row.openable) composer.openAttachment(row.index)
                Keys.onSpacePressed: if (row.openable) composer.openAttachment(row.index)
                Accessible.role: Accessible.Button
                Accessible.name: row.label + " " + row.detailText
                                 + (row.auto ? " " + I18n.tr("language.auto") : "")
                Accessible.description: row.openable ? I18n.tr("context.openAttachment", { name: row.name }) : ""
                Accessible.onPressAction: if (row.openable) composer.openAttachment(row.index)

                HoverHandler {
                    id: rowHover
                    cursorShape: row.openable ? Qt.PointingHandCursor : Qt.ArrowCursor
                }
                TapHandler {
                    enabled: row.openable
                    onTapped: composer.openAttachment(row.index)
                }
                ToolTip.visible: rowHover.hovered && row.openable
                ToolTip.text: I18n.tr("context.openAttachment", { name: row.name })
                ToolTip.delay: 600

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 2
                    anchors.rightMargin: 6
                    spacing: 6
                    IconButton {
                        implicitWidth: 24
                        implicitHeight: 24
                        iconSize: 11
                        iconName: "close"
                        enabled: composer.inputEnabled
                        opacity: enabled ? 1 : 0.5
                        tip: row.kind === "image"
                             ? I18n.tr("images.removeLabel", { name: row.name })
                             : I18n.tr("snippet.removeLabel", { name: row.name })
                        Accessible.name: tip
                        onClicked: composer.removeAttachment(row.index)
                    }
                    Icon {
                        name: row.kind === "image" ? "image" : "file"
                        size: 13
                        color: Theme.subtle
                    }
                    Text {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 40
                        text: row.label
                        textFormat: Text.PlainText
                        elide: Text.ElideMiddle
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontSmall
                        color: Theme.text
                    }
                    Badge {
                        visible: row.auto
                        text: I18n.tr("language.auto")
                    }
                    Text {
                        text: row.detailText
                        font.family: Theme.sans
                        font.pixelSize: 11
                        color: Theme.subtle
                    }
                }
            }
        }
    }

    Card {
        Layout.fillWidth: true
        objectName: "contextSent"
        visible: !chats.current.isDraft

        Text {
            Layout.fillWidth: true
            text: I18n.tr("context.alreadySent")
            font.family: Theme.sans
            font.pixelSize: 14
            font.weight: Font.DemiBold
            color: Theme.text
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        Text {
            Layout.fillWidth: true
            visible: root.blocks.length === 0
            text: I18n.tr("context.nothingSent")
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }
        Repeater {
            model: root.blocks
            delegate: Rectangle {
                id: sent
                required property var modelData
                Layout.fillWidth: true
                implicitHeight: 30
                radius: Theme.radius
                color: sentHover.hovered ? Theme.sunken : "transparent"
                border.width: activeFocus ? 2 : 0
                border.color: Theme.focusRing
                activeFocusOnTab: true
                Accessible.role: Accessible.Button
                Accessible.name: sent.modelData.name + " " + I18n.tr("block.versionShort", { n: sent.modelData.version })
                Accessible.description: I18n.tr("context.fragmentTitle")
                Accessible.onPressAction: root.sentClicked(sent.modelData.blockId, sent.modelData.name)
                Keys.onReturnPressed: root.sentClicked(sent.modelData.blockId, sent.modelData.name)
                Keys.onEnterPressed: root.sentClicked(sent.modelData.blockId, sent.modelData.name)
                Keys.onSpacePressed: root.sentClicked(sent.modelData.blockId, sent.modelData.name)
                HoverHandler { id: sentHover; cursorShape: Qt.PointingHandCursor }
                TapHandler { onTapped: root.sentClicked(sent.modelData.blockId, sent.modelData.name) }
                ToolTip.visible: sentHover.hovered
                ToolTip.text: I18n.tr("context.fragmentTitle")
                ToolTip.delay: 600
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 8
                    anchors.rightMargin: 6
                    spacing: 6
                    Icon { name: "file"; size: 13; color: Theme.subtle }
                    Text {
                        Layout.fillWidth: true
                        text: sent.modelData.name
                        textFormat: Text.PlainText
                        elide: Text.ElideMiddle
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontSmall
                        color: Theme.text
                    }
                    Text {
                        text: I18n.tr("block.versionShort", { n: sent.modelData.version })
                        font.family: Theme.sans
                        font.pixelSize: 11
                        color: Theme.subtle
                    }
                }
            }
        }
    }
}
