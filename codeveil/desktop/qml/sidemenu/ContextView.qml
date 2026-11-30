import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Context view of the open chat: back button, title, pending NEW_ names and fragments.
Flickable {
    id: root
    signal fragmentClicked(string blockId, string name)

    readonly property var chat: chats.current
    // Typed real names by NEW_ name: the rows are rebuilt on every change of the chat.
    property var drafts: ({})
    property string draftsChatId: ""
    onChatChanged: {
        const id = chat.chatId || ""
        if (id !== draftsChatId) { draftsChatId = id; drafts = ({}) }
    }

    contentWidth: width
    contentHeight: column.implicitHeight + 12
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: AppScrollBar {}

    ColumnLayout {
        id: column
        x: 12
        width: root.width - 24
        spacing: 8

        // "<- Chats"
        Rectangle {
            Layout.fillWidth: true
            Layout.topMargin: 4
            implicitHeight: 30
            radius: Theme.radius
            color: backHover.hovered ? Theme.sunken : "transparent"
            border.width: activeFocus ? 2 : 0
            border.color: Theme.focusRing
            activeFocusOnTab: true
            Keys.onReturnPressed: chats.showList()
            Keys.onEnterPressed: chats.showList()
            Keys.onSpacePressed: chats.showList()
            Accessible.onPressAction: chats.showList()
            HoverHandler { id: backHover; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: chats.showList() }
            Accessible.role: Accessible.Button
            Accessible.name: I18n.tr("context.backLabel")
            Row {
                anchors.verticalCenter: parent.verticalCenter
                x: 6
                spacing: 6
                Icon { anchors.verticalCenter: parent.verticalCenter; name: "back"; size: 14; color: Theme.subtle }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: I18n.tr("sideMenu.chats")
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontBody
                    color: Theme.text
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Text {
                Layout.fillWidth: true
                text: root.chat.isNew ? I18n.tr("chat.new") : (root.chat.title || "")
                wrapMode: Text.WordWrap
                font.family: Theme.sans
                font.pixelSize: 15
                font.weight: Font.DemiBold
                color: Theme.text
            }
            Badge { visible: !!root.chat.profile; text: root.chat.profile || "" }
        }

        Text {
            Layout.fillWidth: true
            visible: !!root.chat.isArchived
            wrapMode: Text.WordWrap
            text: I18n.tr("chat.archivedReadOnly")
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }

        // NEW_ names to rename
        Section {
            Layout.fillWidth: true
            title: I18n.tr("context.newPending")
            stateKey: "context.newPending"
            Text {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: root.chat.newPending && root.chat.newPending.length > 0
                      ? I18n.tr("context.newIntro") : I18n.tr("common.none")
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                color: Theme.subtle
            }
            Repeater {
                model: root.chat.newPending || []
                delegate: NewNameRow {
                    required property var modelData
                    Layout.fillWidth: true
                    name: modelData.name
                    places: modelData.places
                    draft: root.drafts[modelData.name] || ""
                    onDraftEdited: (text) => root.drafts[modelData.name] = text
                }
            }
            Repeater {
                model: root.chat.newNamed || []
                delegate: Text {
                    required property var modelData
                    Layout.fillWidth: true
                    text: modelData.name + " = " + modelData.real
                    elide: Text.ElideRight
                    font.family: Theme.mono
                    font.pixelSize: 11
                    color: Theme.subtle
                }
            }
        }

        // Chat fragments
        Section {
            Layout.fillWidth: true
            title: I18n.tr("context.fragments")
            stateKey: "context.fragments"
            Text {
                Layout.fillWidth: true
                visible: !root.chat.blocks || root.chat.blocks.length === 0
                text: I18n.tr("common.none")
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                color: Theme.subtle
            }
            Repeater {
                model: root.chat.blocks || []
                delegate: Rectangle {
                    id: frag
                    required property var modelData
                    Layout.fillWidth: true
                    implicitHeight: 28
                    radius: Theme.radius
                    color: fragHover.hovered ? Theme.sunken : "transparent"
                    border.width: activeFocus ? 2 : 0
                    border.color: Theme.focusRing
                    activeFocusOnTab: true
                    Accessible.role: Accessible.Button
                    Accessible.name: frag.modelData.name + " " + I18n.tr("block.versionShort", { n: frag.modelData.version })
                    Accessible.description: I18n.tr("context.fragmentTitle")
                    Accessible.onPressAction: root.fragmentClicked(frag.modelData.blockId, frag.modelData.name)
                    Keys.onReturnPressed: root.fragmentClicked(frag.modelData.blockId, frag.modelData.name)
                    Keys.onEnterPressed: root.fragmentClicked(frag.modelData.blockId, frag.modelData.name)
                    Keys.onSpacePressed: root.fragmentClicked(frag.modelData.blockId, frag.modelData.name)
                    HoverHandler { id: fragHover; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: root.fragmentClicked(frag.modelData.blockId, frag.modelData.name) }
                    ToolTip.visible: fragHover.hovered || frag.activeFocus
                    ToolTip.text: I18n.tr("context.fragmentTitle")
                    ToolTip.delay: 600
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 6
                        anchors.rightMargin: 6
                        spacing: 6
                        Icon { name: "file"; size: 13; color: Theme.subtle }
                        Text {
                            Layout.fillWidth: true
                            text: frag.modelData.name
                            elide: Text.ElideRight
                            font.family: Theme.mono
                            font.pixelSize: Theme.fontSmall
                            color: Theme.text
                        }
                        Text {
                            text: I18n.tr("block.versionShort", { n: frag.modelData.version })
                            font.family: Theme.sans
                            font.pixelSize: 11
                            color: Theme.subtle
                        }
                    }
                }
            }
        }
    }
}
