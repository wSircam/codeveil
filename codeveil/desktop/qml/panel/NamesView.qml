import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Names tab of the Context panel: the NEW_ names the AI invented that have
// no real name yet, grouped like the Files tab (snippets, files, folders,
// pull request, and names only seen in the answers) and, inside a group,
// by the file where each name first appears. The "i" button explains what
// these names are.
ColumnLayout {
    id: root
    spacing: 12

    readonly property var chat: chats.current
    readonly property var groups: chat.newGroups || []
    readonly property var named: chat.newNamed || []
    // Typed real names by NEW_ name: the rows are rebuilt on every change of the chat.
    property var drafts: ({})
    property string draftsChatId: ""
    onChatChanged: {
        const id = chat.chatId || ""
        if (id !== draftsChatId) { draftsChatId = id; drafts = ({}) }
    }

    function placeText(place) {
        return place.key ? I18n.tr(place.key, place.params) : place.text
    }

    Card {
        Layout.fillWidth: true
        objectName: "namesCard"

        RowLayout {
            Layout.fillWidth: true
            spacing: 4
            Text {
                Layout.fillWidth: true
                text: I18n.tr("names.title")
                wrapMode: Text.Wrap
                font.family: Theme.sans
                font.pixelSize: 14
                font.weight: Font.DemiBold
                color: Theme.text
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            IconButton {
                id: infoButton
                objectName: "namesInfo"
                implicitWidth: 26
                implicitHeight: 26
                iconSize: 15
                iconName: "info"
                active: balloon?.visible ?? false
                tip: I18n.tr("names.infoLabel")
                onClicked: balloon.visible ? balloon.close() : balloon.open()

                Popup {
                    id: balloon
                    objectName: "namesBalloon"
                    y: infoButton.height + 6
                    x: infoButton.width - width
                    width: Math.min(300, root.width)
                    padding: 14
                    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
                    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; easing.type: Theme.ease; duration: Theme.animMs } }
                    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; easing.type: Theme.easeExit; duration: Theme.fastMs } }
                    background: Rectangle { radius: 8; color: Theme.panel; border.color: Theme.borderStrong }
                    contentItem: ColumnLayout {
                        spacing: 8
                        Repeater {
                            model: ["names.info1", "names.info2", "names.info3"]
                            delegate: Text {
                                required property string modelData
                                Layout.fillWidth: true
                                text: I18n.tr(modelData)
                                wrapMode: Text.Wrap
                                font.family: Theme.sans
                                font.pixelSize: Theme.fontSmall
                                color: Theme.text
                            }
                        }
                        // The kind badges and what they mean.
                        Flow {
                            Layout.fillWidth: true
                            spacing: 10
                            Repeater {
                                model: ["class", "function", "property"]
                                delegate: Row {
                                    required property string modelData
                                    spacing: 4
                                    KindBadge { kind: parent.modelData }
                                    Text {
                                        anchors.verticalCenter: parent.verticalCenter
                                        text: I18n.tr("names.kind." + parent.modelData)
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
        }

        Text {
            Layout.fillWidth: true
            text: root.groups.length > 0 ? I18n.tr("names.intro") : I18n.tr("names.none")
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }

        // One collapsible section per group; empty groups are not listed.
        Repeater {
            model: root.groups
            delegate: Section {
                id: groupSection
                required property var modelData
                Layout.fillWidth: true
                stateKey: "names.group." + modelData.group
                title: I18n.tr(modelData.group === "responses" ? "names.group.responses"
                                                              : "context.group." + modelData.group)
                       + " (" + modelData.count + ")"

                Repeater {
                    model: groupSection.modelData.files
                    // Each file (or answer) is its own tinted box, so its
                    // names read as one group.
                    delegate: Rectangle {
                        id: fileBox
                        required property var modelData
                        required property int index
                        Layout.fillWidth: true
                        Layout.topMargin: index > 0 ? 10 : 2
                        implicitHeight: fileBlock.implicitHeight + 20
                        radius: Theme.radius
                        color: Theme.sunken
                        border.color: Theme.border
                    ColumnLayout {
                        id: fileBlock
                        readonly property var modelData: fileBox.modelData
                        x: 10
                        y: 10
                        width: fileBox.width - 20
                        spacing: 12

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            Icon {
                                name: fileBlock.modelData.place.key ? "chat" : "file"
                                size: 13
                                color: Theme.subtle
                            }
                            Text {
                                Layout.fillWidth: true
                                text: root.placeText(fileBlock.modelData.place)
                                elide: Text.ElideMiddle
                                font.family: fileBlock.modelData.place.key ? Theme.sans : Theme.mono
                                font.pixelSize: 11
                                font.weight: Font.Medium
                                color: Theme.subtle
                            }
                        }

                        Repeater {
                            model: fileBlock.modelData.names
                            delegate: NewNameRow {
                                required property var modelData
                                Layout.fillWidth: true
                                Layout.leftMargin: 4
                                name: modelData.name
                                kind: modelData.kind
                                also: modelData.also
                                locked: !!root.chat.isDraft
                                draft: root.drafts[modelData.name] || ""
                                onDraftEdited: (text) => root.drafts[modelData.name] = text
                            }
                        }
                    }
                    }
                }
            }
        }
    }

    // Names already given, for reference (collapsed by default).
    Card {
        Layout.fillWidth: true
        visible: root.named.length > 0
        Section {
            Layout.fillWidth: true
            open: false
            stateKey: "names.named"
            title: I18n.tr("names.named", { count: root.named.length })
            Repeater {
                model: root.named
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
    }
}
