import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "theme"
import "components"
import "screens"
import "shell"
import "screens/dialogs"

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

        // Side column: 56 px icon rail, or the full menu when open.
        SideMenu {
            Layout.fillHeight: true
            Layout.preferredWidth: appState.sideMenuOpen ? 264 : 56
            clip: true
            Behavior on Layout.preferredWidth { NumberAnimation { duration: Theme.slideMs; easing.type: Theme.ease } }
        }

        // Center column
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            TopBar { Layout.fillWidth: true; z: 1 }

            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Loader {
                    id: centerLoader
                    objectName: "centerLoader"
                    anchors.fill: parent
                    sourceComponent: startup.draftBlocked ? emptyC : timelineC
                }
            }

            Composer { id: composerBar; Layout.fillWidth: true }
        }

        // Right panel (resizable)
        Item {
            Layout.fillHeight: true
            // Animate only the open/close fraction so dragging the handle stays instant.
            property real shown: appState.panelOpen ? 1 : 0
            Behavior on shown { NumberAnimation { duration: Theme.slideMs; easing.type: Theme.ease } }
            // The chosen width, narrowed (down to the panel minimum) so the
            // chat column keeps a tenth of the window (menu.panel_width_max).
            readonly property real fitWidth: Math.min(appState.panelWidth,
                review.panelWidthMax(win.width, appState.sideMenuOpen ? 264 : 56))
            Layout.preferredWidth: fitWidth * shown
            clip: true
            // A closed panel must leave the Tab order and ignore keys.
            visible: shown > 0
            RightPanel {
                width: parent.fitWidth
                height: parent.height
            }
        }
    }

    // After Settings closes: to the message field if the app can be used now,
    // otherwise to the button of the empty state. The diagnosis refreshes
    // asynchronously after a save, so it waits a moment.
    Connections {
        target: appState
        function onSettingsOpenChanged() {
            if (!appState.settingsOpen) focusTimer.restart()
        }
    }
    Timer {
        id: focusTimer
        interval: 250
        onTriggered: {
            if (appState.settingsOpen) return
            if (!startup.needsSetup) composerBar.focusField()
            else if (centerLoader.item && centerLoader.item.focusButton) centerLoader.item.focusButton()
        }
    }
    // Setup completed while the empty state was shown: tell screen readers.
    Connections {
        target: startup
        function onDraftBlockedChanged() {
            if (!startup.draftBlocked && win.wasBlocked)
                announcer.Accessible.announce(I18n.tr("startup.ready"), Accessible.Polite)
            win.wasBlocked = startup.draftBlocked
        }
    }
    property bool wasBlocked: startup.draftBlocked
    Item { id: announcer; visible: false; Accessible.role: Accessible.Pane }

    Component { id: emptyC; EmptyState {} }
    Component { id: timelineC; Timeline {} }

    SettingsDialog {}

    // Project dialogs, one instance each for every screen (side menu rows,
    // top bar, Projects tree): opened through the chats bridge.
    MoveChatDialog { id: moveDialog }
    ProjectDialog { id: projectDialog }
    Connections {
        target: chats
        function onMoveDialogRequested(chatId) { moveDialog.show(chatId) }
        function onProjectDialogRequested(mode, projectId, subprojectId) {
            projectDialog.show(mode, projectId, subprojectId)
        }
    }
}
