import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// Shown when no provider is configured (startup.needsSetup).
// Owned by the startup work package.
Item {
    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(420, parent.width - 48)
        spacing: 10

        Rectangle {
            Layout.alignment: Qt.AlignHCenter
            width: 52; height: 52; radius: 26
            color: Theme.accentSoft
            Icon { anchors.centerIn: parent; name: "key"; size: 24; color: Theme.accent }
        }
        Text {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            text: I18n.tr("desktop.empty.title")
            font.family: Theme.sans
            font.pixelSize: 18
            font.weight: Font.DemiBold
            color: Theme.text
        }
        Text {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            text: I18n.tr("desktop.empty.body")
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            color: Theme.subtle
        }
        AccentButton {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 6
            text: I18n.tr("desktop.empty.button")
            onClicked: appState.openSettings(0)
        }
    }
}
