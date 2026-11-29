import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "theme"
import "components"
import "screens"
import "shell"

// Layout only: side menu | top bar + center + composer | right panel.
// Each screen lives in its own file under screens/.
ApplicationWindow {
    id: win
    title: Qt.application.name
    width: 1400
    height: 860
    minimumWidth: 900
    minimumHeight: 600
    visible: true
    color: Theme.bg
    menuBar: AppMenuBar {}

    font.family: Theme.sans
    font.pixelSize: Theme.fontBody

    // The Basic style reads these roles (tooltips, text selection, etc.).
    palette.window: Theme.bg
    palette.windowText: Theme.text
    palette.base: Theme.panel
    palette.text: Theme.text
    palette.button: Theme.panel
    palette.buttonText: Theme.text
    palette.highlight: Theme.accent
    palette.highlightedText: Theme.textOnAccent
    palette.toolTipBase: Theme.panel
    palette.toolTipText: Theme.text
    palette.mid: Theme.border
    palette.dark: Theme.border

    ShellActions {}

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // Side menu (collapsible)
        Item {
            Layout.fillHeight: true
            Layout.preferredWidth: appState.sideMenuOpen ? 264 : 0
            clip: true
            Behavior on Layout.preferredWidth { NumberAnimation { duration: Theme.animMs; easing.type: Easing.OutCubic } }
            SideMenu {
                width: 264
                height: parent.height
            }
        }

        // Center column
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            TopBar { Layout.fillWidth: true }

            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Loader {
                    anchors.fill: parent
                    sourceComponent: startup.needsSetup ? emptyC : timelineC
                }
            }

            Composer { Layout.fillWidth: true }
        }

        // Right panel (resizable)
        Item {
            Layout.fillHeight: true
            // Animate only the open/close fraction so dragging the handle stays instant.
            property real shown: appState.panelOpen ? 1 : 0
            Behavior on shown { NumberAnimation { duration: Theme.animMs; easing.type: Easing.OutCubic } }
            Layout.preferredWidth: appState.panelWidth * shown
            clip: true
            RightPanel {
                width: appState.panelWidth
                height: parent.height
            }
        }
    }

    Component { id: emptyC; EmptyState {} }
    Component { id: timelineC; Timeline {} }

    SettingsDialog {}
}
