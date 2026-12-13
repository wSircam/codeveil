import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../theme"
import "../../components"

// The whole request of the last send, as the AI received it (obfuscated):
// the header, the earlier messages and answers, and the last message.
Popup {
    id: dlg
    objectName: "promptDialog"
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    width: Math.min(860, (parent ? parent.width : 900) - 80)
    height: (parent ? parent.height : 700) - 100
    padding: 20
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; easing.type: Theme.ease; duration: Theme.animMs } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; easing.type: Theme.easeExit; duration: Theme.fastMs } }
    Overlay.modal: Rectangle { color: Theme.dark ? "#a6000000" : "#66000000" }
    background: Rectangle {
        radius: Theme.radiusLarge
        color: Theme.panel
        border.color: Theme.borderStrong
    }

    contentItem: ColumnLayout {
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Text {
                Layout.fillWidth: true
                text: I18n.tr("review.promptTitle")
                elide: Text.ElideRight
                font.family: Theme.sans
                font.pixelSize: 16
                font.weight: Font.DemiBold
                color: Theme.text
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            AccentButton {
                outlined: true
                text: I18n.tr("common.copy")
                onClicked: review.copyLastPrompt()
            }
            IconButton {
                iconName: "close"
                tip: I18n.tr("common.close")
                onClicked: dlg.close()
            }
        }
        Text {
            Layout.fillWidth: true
            text: I18n.tr("review.promptHint")
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: Theme.radius
            color: Theme.sunken
            Flickable {
                id: flick
                anchors.fill: parent
                anchors.margins: 10
                contentWidth: width
                contentHeight: promptText.implicitHeight
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: AppScrollBar {}
                TextEdit {
                    id: promptText
                    width: flick.width - 12
                    text: review.lastPrompt
                    textFormat: TextEdit.PlainText
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextEdit.Wrap
                    font.family: Theme.mono
                    font.pixelSize: Theme.fontSmall
                    color: Theme.text
                    selectionColor: Theme.accentSoft
                    selectedTextColor: Theme.text
                }
            }
        }
    }
    onOpened: flick.contentY = 0
}
