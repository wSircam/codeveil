import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Modal settings. Opened and closed through appState.settingsOpen.
// Placeholder content; owned by the settings work package.
Popup {
    id: dlg
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    padding: 0
    width: Math.min(860, parent.width - 48)
    height: Math.min(560, parent.height - 48)
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    Connections {
        target: appState
        function onSettingsOpenChanged() { appState.settingsOpen ? dlg.open() : dlg.close() }
    }
    onClosed: appState.settingsOpen = false

    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 140 }
        NumberAnimation { property: "scale"; from: 0.97; to: 1; duration: 140; easing.type: Easing.OutCubic }
    }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 100 } }
    Overlay.modal: Rectangle { color: "#66000000" }
    background: Rectangle {
        radius: Theme.radiusLarge
        color: Theme.bg
        border.color: Theme.border
    }

    contentItem: ColumnLayout {
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 16
            Text {
                Layout.fillWidth: true
                text: I18n.tr("topbar.settings")
                font.family: Theme.sans
                font.pixelSize: 16
                font.weight: Font.DemiBold
                color: Theme.text
            }
            IconButton {
                iconName: "close"
                tip: I18n.tr("common.close")
                onClicked: appState.closeSettings()
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Text {
                anchors.centerIn: parent
                text: I18n.tr("desktop.settings.placeholder")
                font.family: Theme.sans
                font.pixelSize: Theme.fontBody
                color: Theme.subtle
            }
        }
    }
}
