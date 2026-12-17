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
    // A sent pull request file: its window (both sides) on `view`
    // ("changes", "base", "head", "code" or "sent").
    signal sentPairClicked(string baseId, string headId, string view)
    // A pending row asks for its window: a pull request file (both sides)
    // or one snippet (its code and How it will be sent).
    signal pairClicked(int index, string view)

    // Badge of a pending pull request file: modified (both sides), or
    // new/removed when the file only has one side.
    function sideBadge(sides) {
        if (sides.length === 2) return I18n.tr("context.sideChanged")
        if (sides.length === 1) return I18n.tr(sides[0] === "head" ? "context.sideAdded" : "context.sideRemoved")
        return ""
    }

    readonly property var blocks: chats.current.blocks || []
    readonly property var prFiles: chats.current.prFiles || []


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
                        implicitHeight: row.isPair ? 44 : 32
                        radius: Theme.radius
                        color: rowHover.hovered && row.openable ? Theme.cardHover : "transparent"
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
                            // A pull request file: its real name, and under it
                            // its badge (Modified / New / Removed) and folder.
                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 40
                                spacing: 2
                                // The pair key is "folder/name".
                                readonly property string path: row.isPair ? row.pair.replace(/^\//, "") : row.label
                                readonly property int cut: row.isPair ? path.lastIndexOf("/") : -1
                                Text {
                                    Layout.fillWidth: true
                                    text: parent.cut >= 0 ? parent.path.slice(parent.cut + 1) : row.label
                                    textFormat: Text.PlainText
                                    elide: Text.ElideMiddle
                                    font.family: Theme.mono
                                    font.pixelSize: Theme.fontSmall
                                    font.weight: row.isPair ? Font.DemiBold : Font.Normal
                                    color: Theme.text
                                }
                                RowLayout {
                                    visible: row.isPair
                                    Layout.fillWidth: true
                                    spacing: 6
                                    Badge { text: root.sideBadge(row.sides) }
                                    Text {
                                        Layout.fillWidth: true
                                        text: parent.parent.cut >= 0 ? parent.parent.path.slice(0, parent.parent.cut) : ""
                                        textFormat: Text.PlainText
                                        elide: Text.ElideRight
                                        font.family: Theme.sans
                                        font.pixelSize: 11
                                        color: Theme.subtle
                                    }
                                }
                            }
                            Badge {
                                visible: row.auto && !row.isPair
                                text: I18n.tr("language.auto")
                            }
                            // How this snippet will travel: its window on
                            // How it will be sent (obfuscated, as the AI gets
                            // it), like the eye of a sent file.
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
                                onClicked: root.pairClicked(row.index, "sent")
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
                    delegate: FileRow {
                        required property var modelData
                        objectName: "contextSentRow"
                        Layout.fillWidth: true
                        path: modelData.name
                        version: I18n.tr("block.versionShort", { n: modelData.version })
                        tip: I18n.tr("context.fragmentTitle")
                        eyeTip: I18n.tr("context.sentObfuscated", { name: modelData.name })
                        onOpened: root.sentClicked(modelData.blockId, modelData.name, "code")
                        onEyeClicked: root.sentClicked(modelData.blockId, modelData.name, "sent")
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
                        readonly property var baseItem: modelData.items.find(i => i.side === "base") || null
                        readonly property var headItem: modelData.items.find(i => i.side === "head") || null
                        function open(view) {
                            root.sentPairClicked(prFile.baseItem ? prFile.baseItem.blockId : "",
                                                 prFile.headItem ? prFile.headItem.blockId : "", view)
                        }
                        objectName: "contextSentPrFile"
                        Layout.fillWidth: true
                        spacing: 0
                        FileRow {
                            objectName: "contextSentPrRow"
                            Layout.fillWidth: true
                            path: prFile.modelData.name
                            badge: I18n.tr(prFile.changed ? "context.sideChanged"
                                           : prFile.headItem ? "context.sideAdded" : "context.sideRemoved")
                            version: prFile.changed ? "" : I18n.tr("block.versionShort", { n: prFile.modelData.items[0].version })
                            tip: I18n.tr("context.comparePair", { name: prFile.modelData.name })
                            eyeTip: I18n.tr("context.sentObfuscated", { name: prFile.modelData.name })
                            onOpened: prFile.open(prFile.changed ? "changes" : "code")
                            onEyeClicked: prFile.open("sent")
                        }
                        Repeater {
                            model: prFile.changed ? prFile.modelData.items : []
                            delegate: FileRow {
                                required property var modelData
                                objectName: "contextSentSideRow"
                                Layout.fillWidth: true
                                indented: true
                                shownName: I18n.tr(modelData.side === "base" ? "context.sideBase" : "context.sideHead")
                                version: I18n.tr("block.versionShort", { n: modelData.version })
                                tip: I18n.tr("context.comparePair", { name: prFile.modelData.name })
                                eyeTip: I18n.tr("context.sentObfuscated", { name: prFile.modelData.name })
                                onOpened: prFile.open(modelData.side)
                                onEyeClicked: prFile.open("sent")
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
