import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Files tab of the Context panel: what the next send will carry ("To send",
// the composer attachments) and the fragments this chat already sent. The
// remove buttons sit on the left so several rows can be removed without
// moving the mouse; a click on a row opens it in the snippet dialog. Last,
// the libraries whose names stay readable in this chat (LibrariesCard).
ColumnLayout {
    id: root
    spacing: 12
    // view: the block dialog's first view ("code", or "sent" for the
    // obfuscated text as it travelled).
    signal sentClicked(string blockId, string name, string view)
    // A pull request file (both sides) asks for the compare dialog.
    signal pairClicked(int index, string view)

    // Side badges of a pull request file: before/after, or new/removed
    // when the file only has one side.
    function sideTexts(sides) {
        if (sides.length === 2) return [I18n.tr("context.sideBase"), I18n.tr("context.sideHead")]
        if (sides.length === 1) return [I18n.tr(sides[0] === "head" ? "context.sideAdded" : "context.sideRemoved")]
        return []
    }

    readonly property var blocks: chats.current.blocks || []
    readonly property var prFiles: chats.current.prFiles || []

    // A sent block: its name (or Before / After under a pull request
    // file), version and eye. A click opens its code, the eye how it was
    // sent.
    component SentRow: Rectangle {
        id: sent
        property var block: ({})
        property bool indented: false
        property string shownName: block.name || ""
        property string badge: ""
        function open(view) { root.sentClicked(sent.block.blockId, sent.block.name, view) }
        objectName: "contextSentRow"
        implicitHeight: 30
        radius: Theme.radius
        color: sentHover.hovered ? Theme.sunken : "transparent"
        border.width: activeFocus ? 2 : 0
        border.color: Theme.focusRing
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: sent.block.name + " " + I18n.tr("block.versionShort", { n: sent.block.version })
        Accessible.description: I18n.tr("context.fragmentTitle")
        Accessible.onPressAction: sent.open("code")
        Keys.onReturnPressed: sent.open("code")
        Keys.onEnterPressed: sent.open("code")
        Keys.onSpacePressed: sent.open("code")
        HoverHandler { id: sentHover; cursorShape: Qt.PointingHandCursor }
        TapHandler { onTapped: sent.open("code") }
        ToolTip.visible: sentHover.hovered
        ToolTip.text: I18n.tr("context.fragmentTitle")
        ToolTip.delay: 600
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: sent.indented ? 30 : 8
            anchors.rightMargin: 6
            spacing: 6
            Icon { visible: !sent.indented; name: "file"; size: 13; color: Theme.subtle }
            Text {
                Layout.fillWidth: true
                text: sent.shownName
                textFormat: Text.PlainText
                elide: Text.ElideMiddle
                font.family: sent.indented ? Theme.sans : Theme.mono
                font.pixelSize: Theme.fontSmall
                color: Theme.text
            }
            Badge { visible: sent.badge !== ""; text: sent.badge }
            Text {
                text: I18n.tr("block.versionShort", { n: sent.block.version })
                font.family: Theme.sans
                font.pixelSize: 11
                color: Theme.subtle
            }
            // Straight to the obfuscated text as it was sent.
            IconButton {
                objectName: "contextSentObfuscated"
                implicitWidth: 24
                implicitHeight: 24
                iconSize: 13
                iconName: "eye"
                tip: I18n.tr("context.sentObfuscated", { name: sent.block.name })
                Accessible.name: tip
                onClicked: sent.open("sent")
            }
        }
    }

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

        // One section per kind of attachment (snippets, files, folders, a
        // pull request, images); a kind with nothing in it is left out.
        Repeater {
            model: ["snippet", "file", "folder", "pr", "image"]
            delegate: ColumnLayout {
                id: section
                required property string modelData
                Layout.fillWidth: true
                spacing: 2
                visible: (composer.attachments.groupCounts[section.modelData] || 0) > 0

                Text {
                    Layout.topMargin: 4
                    text: I18n.tr("context.group." + section.modelData) + " ("
                          + (composer.attachments.groupCounts[section.modelData] || 0) + ")"
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontSmall
                    font.weight: Font.DemiBold
                    color: Theme.subtle
                    Accessible.role: Accessible.Heading
                    Accessible.name: text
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
                        required property string group
                        required property string pair
                        required property bool lead
                        required property var sides
                        required property string pairName
                        // One row per changed file of a pull request: it
                        // stands for its base and head pieces.
                        readonly property bool isPair: row.pair !== ""
                        readonly property bool openable: kind !== "image" && composer.inputEnabled
                        readonly property string label: row.isPair ? row.pairName
                            : kind === "image" ? name : Msg.tr(pill)
                        function activate() {
                            if (!row.openable) return
                            if (row.isPair) root.pairClicked(row.index, "")
                            else composer.openAttachment(row.index)
                        }
                        readonly property string detailText: {
                            const lines = Msg.tr(row.detail)
                            return row.range !== "" ? row.range + " (" + lines + ")" : lines
                        }

                        Layout.fillWidth: true
                        visible: row.group === section.modelData && row.lead
                        implicitHeight: 32
                        radius: Theme.radius
                        color: rowHover.hovered && row.openable ? Theme.sunken : "transparent"
                        border.width: activeFocus ? 2 : 0
                        border.color: Theme.focusRing
                        Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.hoverMs } }

                        activeFocusOnTab: row.openable
                        Keys.onReturnPressed: row.activate()
                        Keys.onEnterPressed: row.activate()
                        Keys.onSpacePressed: row.activate()
                        Accessible.role: Accessible.Button
                        Accessible.name: row.label + " " + row.detailText
                                         + (row.auto ? " " + I18n.tr("language.auto") : "")
                        Accessible.description: !row.openable ? ""
                            : row.isPair ? I18n.tr("context.comparePair", { name: row.label })
                            : I18n.tr("context.openAttachment", { name: row.name })
                        Accessible.onPressAction: row.activate()

                        HoverHandler {
                            id: rowHover
                            cursorShape: row.openable ? Qt.PointingHandCursor : Qt.ArrowCursor
                        }
                        TapHandler {
                            enabled: row.openable
                            onTapped: row.activate()
                        }
                        ToolTip.visible: rowHover.hovered && row.openable
                        ToolTip.text: row.isPair ? I18n.tr("context.comparePair", { name: row.pair.replace(/^\//, "") })
                                                 : I18n.tr("context.openAttachment", { name: row.name })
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
                                     : I18n.tr("snippet.removeLabel", { name: row.isPair ? row.label : row.name })
                                Accessible.name: tip
                                onClicked: row.isPair ? composer.removePair(row.index)
                                                      : composer.removeAttachment(row.index)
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
                                visible: row.auto && !row.isPair
                                text: I18n.tr("language.auto")
                            }
                            Repeater {
                                model: row.isPair ? root.sideTexts(row.sides) : []
                                Badge { required property string modelData; text: modelData }
                            }
                            // How this snippet will travel: the preview with
                            // its box open (obfuscated, as the AI gets it).
                            IconButton {
                                objectName: "contextPreviewAttachment"
                                visible: row.kind !== "image"
                                implicitWidth: 24
                                implicitHeight: 24
                                iconSize: 13
                                iconName: "eye"
                                enabled: composer.inputEnabled && composer.canSend
                                opacity: enabled ? 1 : 0.5
                                tip: I18n.tr("context.previewAttachment", { name: row.name })
                                Accessible.name: tip
                                // A pull request file: its window, on How it
                                // will be sent (like a sent file's eye).
                                onClicked: row.isPair ? root.pairClicked(row.index, "sent")
                                                      : composer.reviewFile(row.index)
                            }
                            Text {
                                visible: !row.isPair
                                text: row.detailText
                                font.family: Theme.sans
                                font.pixelSize: 11
                                color: Theme.subtle
                            }
                        }
                    }
                }
            }
        }
        // Pull request files that were not sent. Each row has a red info
        // icon; a click (or Enter) shows why under it, hovering shows it too.
        ColumnLayout {
            objectName: "contextNotSent"
            Layout.fillWidth: true
            spacing: 2
            visible: composer.prSkipped.length > 0

            Text {
                Layout.topMargin: 4
                text: I18n.tr("context.notSent", { count: composer.prSkipped.length })
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                font.weight: Font.DemiBold
                color: Theme.error
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            Text {
                Layout.fillWidth: true
                Layout.bottomMargin: 2
                text: I18n.tr("context.notSentHint")
                wrapMode: Text.Wrap
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                color: Theme.subtle
            }

            Repeater {
                model: composer.prSkipped
                delegate: Rectangle {
                    id: skippedRow
                    required property var modelData
                    property bool open: false
                    readonly property string why: Msg.tr(skippedRow.modelData.why)

                    Layout.fillWidth: true
                    implicitHeight: skippedColumn.implicitHeight + 8
                    radius: Theme.radius
                    color: skippedHover.hovered || skippedRow.open ? Theme.sunken : "transparent"
                    border.width: activeFocus ? 2 : 0
                    border.color: Theme.focusRing
                    Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.hoverMs } }

                    activeFocusOnTab: true
                    Keys.onReturnPressed: skippedRow.open = !skippedRow.open
                    Keys.onEnterPressed: skippedRow.open = !skippedRow.open
                    Keys.onSpacePressed: skippedRow.open = !skippedRow.open
                    Accessible.role: Accessible.Button
                    Accessible.name: I18n.tr("context.notSentLabel", { name: skippedRow.modelData.path })
                    Accessible.description: skippedRow.why
                    Accessible.onPressAction: skippedRow.open = !skippedRow.open

                    HoverHandler { id: skippedHover; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: skippedRow.open = !skippedRow.open }
                    ToolTip.visible: skippedHover.hovered && !skippedRow.open
                    ToolTip.text: skippedRow.why
                    ToolTip.delay: 400

                    ColumnLayout {
                        id: skippedColumn
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        anchors.topMargin: 4
                        anchors.leftMargin: 8
                        anchors.rightMargin: 6
                        spacing: 4
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            Icon { name: "info"; size: 14; color: Theme.error }
                            Text {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 40
                                text: skippedRow.modelData.path
                                textFormat: Text.PlainText
                                elide: Text.ElideMiddle
                                font.family: Theme.mono
                                font.pixelSize: Theme.fontSmall
                                color: Theme.subtle
                            }
                            Icon {
                                name: skippedRow.open ? "chevronDown" : "chevronRight"
                                size: 12
                                color: Theme.subtle
                            }
                        }
                        Text {
                            Layout.fillWidth: true
                            Layout.leftMargin: 20
                            Layout.bottomMargin: 2
                            visible: skippedRow.open
                            text: skippedRow.why
                            wrapMode: Text.Wrap
                            font.family: Theme.sans
                            font.pixelSize: Theme.fontSmall
                            color: Theme.text
                        }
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
            model: ["snippet", "file", "folder", "pr"]
            delegate: ColumnLayout {
                id: sentSection
                required property string modelData
                readonly property int count: sentSection.modelData === "pr" ? root.prFiles.length
                    : root.blocks.filter(b => b.group === sentSection.modelData).length
                Layout.fillWidth: true
                spacing: 2
                visible: count > 0

                Text {
                    Layout.topMargin: 4
                    text: I18n.tr("context.group." + sentSection.modelData) + " (" + sentSection.count + ")"
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontSmall
                    font.weight: Font.DemiBold
                    color: Theme.subtle
                    Accessible.role: Accessible.Heading
                    Accessible.name: text
                }

                // Snippets, files and folder pieces: one row per block.
                Repeater {
                    model: sentSection.modelData === "pr" ? []
                           : root.blocks.filter(b => b.group === sentSection.modelData)
                    delegate: SentRow {
                        required property var modelData
                        Layout.fillWidth: true
                        block: modelData
                    }
                }
                // A pull request: one row per file with its badge (Modified,
                // New, Removed); a modified file lists Before and After under
                // it, each with its version and eye.
                Repeater {
                    model: sentSection.modelData === "pr" ? root.prFiles : []
                    delegate: ColumnLayout {
                        id: prFile
                        required property var modelData
                        readonly property bool changed: modelData.items.length > 1
                        objectName: "contextSentPrFile"
                        Layout.fillWidth: true
                        spacing: 0
                        RowLayout {
                            visible: prFile.changed
                            Layout.fillWidth: true
                            Layout.leftMargin: 8
                            Layout.rightMargin: 6
                            Layout.preferredHeight: 30
                            spacing: 6
                            Icon { name: "file"; size: 13; color: Theme.subtle }
                            Text {
                                Layout.fillWidth: true
                                text: prFile.modelData.name
                                textFormat: Text.PlainText
                                elide: Text.ElideMiddle
                                font.family: Theme.mono
                                font.pixelSize: Theme.fontSmall
                                color: Theme.text
                            }
                            Badge { text: I18n.tr("context.sideChanged") }
                        }
                        Repeater {
                            model: prFile.modelData.items
                            delegate: SentRow {
                                required property var modelData
                                Layout.fillWidth: true
                                block: modelData
                                indented: prFile.changed
                                shownName: prFile.changed
                                    ? I18n.tr(modelData.side === "base" ? "context.sideBase" : "context.sideHead")
                                    : prFile.modelData.name
                                badge: prFile.changed ? ""
                                    : I18n.tr(modelData.side === "head" ? "context.sideAdded" : "context.sideRemoved")
                            }
                        }
                    }
                }
            }
        }
    }

    LibrariesCard {
        Layout.fillWidth: true
    }
}
