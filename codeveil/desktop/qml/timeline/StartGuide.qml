import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// Welcome block of an empty new chat: logo mark, title, the three how-to
// cards (icon, title and one line; `steps` are i18n keys from the startup
// bridge, each with a "<key>Title" sibling) and a tip about pull request
// review. The cards sit in one row unless the window is narrow, and fade
// and slide in when the guide appears (no motion when the OS asks for less).
ColumnLayout {
    id: root
    property var steps: []
    readonly property var icons: ["paperclip", "eye", "arrowUp"]
    spacing: 16

    // Restart the entrance each time the guide is shown (a new chat).
    property int entrance: 0
    onVisibleChanged: if (visible) entrance++

    Rectangle {
        Layout.alignment: Qt.AlignHCenter
        implicitWidth: 44
        implicitHeight: 44
        radius: 22
        color: Theme.accentSoft
        Rectangle {
            anchors.centerIn: parent
            width: 18
            height: 18
            radius: 9
            color: Theme.accent
        }
    }

    Text {
        Layout.fillWidth: true
        text: I18n.tr("desktop.guide.title")
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        font.family: Theme.sans
        font.pixelSize: 22
        font.weight: Font.DemiBold
        color: Theme.text
    }

    GridLayout {
        id: cards
        objectName: "guideCards"
        Layout.fillWidth: true
        columns: width >= 3 * 180 + 24 ? 3 : 1
        columnSpacing: 12
        rowSpacing: 12
        uniformCellWidths: true
        uniformCellHeights: columns === 3

        Repeater {
            model: root.steps
            delegate: Rectangle {
                id: card
                required property int index
                required property string modelData
                Layout.fillWidth: true
                Layout.fillHeight: true
                implicitHeight: cardCol.implicitHeight + 32
                radius: 12
                color: Theme.sunken
                border.width: 1
                border.color: Theme.border

                // Entrance: fade + short slide, staggered per card.
                opacity: 1
                transform: Translate { id: shift; y: 0 }
                Connections {
                    target: root
                    function onEntranceChanged() {
                        if (!Theme.motion) return
                        card.opacity = 0
                        shift.y = 10
                        appear.restart()
                    }
                }
                SequentialAnimation {
                    id: appear
                    PauseAnimation { duration: card.index * 60 }
                    ParallelAnimation {
                        NumberAnimation { target: card; property: "opacity"; to: 1; duration: 180; easing.type: Easing.OutCubic }
                        NumberAnimation { target: shift; property: "y"; to: 0; duration: 180; easing.type: Easing.OutCubic }
                    }
                }

                Column {
                    id: cardCol
                    x: 16
                    y: 16
                    width: parent.width - 32
                    spacing: 8
                    Rectangle {
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: 34
                        height: 34
                        radius: 17
                        color: Theme.accentSoft
                        Icon {
                            anchors.centerIn: parent
                            name: root.icons[card.index] || "check"
                            size: 16
                            color: Theme.accent
                        }
                    }
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        text: I18n.tr(card.modelData + "Title")
                        wrapMode: Text.Wrap
                        font.family: Theme.sans
                        font.pixelSize: Theme.fontBody
                        font.weight: Font.DemiBold
                        color: Theme.text
                    }
                    Text {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        text: I18n.tr(card.modelData)
                        wrapMode: Text.Wrap
                        font.family: Theme.sans
                        font.pixelSize: Theme.fontSmall
                        color: Theme.subtle
                    }
                }
            }
        }
    }

    // Tip: a pasted pull request link is fetched with gh and reviewed.
    Rectangle {
        objectName: "prReviewTip"
        Layout.fillWidth: true
        implicitHeight: tipText.implicitHeight + 24
        radius: 12
        color: Theme.accentSoft
        Text {
            id: tipText
            x: 14
            y: 12
            width: parent.width - 28
            text: I18n.tr("desktop.guide.prTip")
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            color: Theme.text
        }
    }
}
