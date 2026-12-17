import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Code pasted in the message: offer to turn it into a snippet.
Rectangle {
    id: codeBar
    // Whether an offer is shown, and its question.
    property bool offering: false
    property string question: ""
    signal dismissed()
    signal accepted()
    objectName: "codeOfferBar"
    Layout.fillWidth: true
    Layout.preferredHeight: codeBar.offering ? codeRow.implicitHeight + 16 : 0
    visible: Layout.preferredHeight > 0
    opacity: codeBar.offering ? 1 : 0
    clip: true
    radius: Theme.radius
    color: Theme.accentSoft
    Behavior on Layout.preferredHeight { NumberAnimation { duration: Theme.animMs; easing.type: Theme.ease } }
    Behavior on opacity { NumberAnimation { duration: Theme.animMs; easing.type: Theme.ease } }
    Accessible.role: Accessible.AlertMessage
    Accessible.name: codeBar.question
    RowLayout {
        id: codeRow
        x: 12
        y: 8
        width: parent.width - 24
        spacing: 8
        Icon {
            Layout.alignment: Qt.AlignTop
            Layout.topMargin: 1
            name: "code"
            size: 14
            color: Theme.accent
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            Text {
                Layout.fillWidth: true
                text: codeBar.question
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                font.weight: Font.DemiBold
                color: Theme.text
            }
            Text {
                Layout.fillWidth: true
                text: I18n.tr("compose.codeOfferWhy")
                wrapMode: Text.Wrap
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                color: Theme.subtle
            }
        }
        AccentButton {
            objectName: "codeOfferDismiss"
            outlined: true
            implicitHeight: 26
            text: I18n.tr("compose.codeOfferDismiss")
            onClicked: codeBar.dismissed()
        }
        AccentButton {
            objectName: "codeOfferAccept"
            implicitHeight: 26
            text: I18n.tr("compose.codeOfferAccept")
            onClicked: codeBar.accepted()
        }
    }
}
