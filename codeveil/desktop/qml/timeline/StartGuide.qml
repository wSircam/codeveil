import QtQuick
import QtQuick.Layouts
import "../theme"

// Welcome block of an empty new chat: logo mark, title and the how-to steps
// (`steps` are i18n keys from the startup bridge), then a tip about pull
// request review.
ColumnLayout {
    id: root
    property var steps: []
    spacing: 16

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

    Flow {
        id: flow
        Layout.fillWidth: true
        spacing: 12
        readonly property int perRow: width >= 3 * 200 + 24 ? 3 : (width >= 2 * 200 + 12 ? 2 : 1)
        readonly property real cardW: (width - (perRow - 1) * spacing) / perRow

        Repeater {
            model: root.steps
            delegate: Rectangle {
                required property int index
                required property string modelData
                width: flow.cardW
                implicitHeight: cardCol.implicitHeight + 28
                height: implicitHeight
                radius: 12
                color: Theme.sunken
                border.width: 1
                border.color: Theme.border

                Column {
                    id: cardCol
                    x: 14
                    y: 14
                    width: parent.width - 28
                    spacing: 6
                    Text {
                        text: String(index + 1)
                        font.family: Theme.sans
                        font.pixelSize: Theme.fontSmall
                        font.weight: Font.DemiBold
                        color: Theme.accent
                    }
                    Text {
                        width: parent.width
                        text: I18n.tr(modelData)
                        wrapMode: Text.Wrap
                        font.family: Theme.sans
                        font.pixelSize: Theme.fontBody
                        color: Theme.text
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
