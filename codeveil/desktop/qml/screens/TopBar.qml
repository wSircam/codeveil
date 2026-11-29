import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Top bar. Placeholder: side menu toggle, title, panel toggle.
// Owned by the side menu work package (title rename, "..." menu).
Rectangle {
    id: root
    color: Theme.bg
    implicitHeight: 46

    readonly property bool hasChat: appState.openChatId !== ""

    Rectangle {
        anchors.bottom: parent.bottom
        width: parent.width
        height: 1
        color: Theme.border
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 10
        anchors.rightMargin: 10
        spacing: 8

        IconButton {
            iconName: "menu"
            tip: I18n.tr("topbar.menuLabel")
            onClicked: appState.sideMenuOpen = !appState.sideMenuOpen
        }

        Text {
            Layout.fillWidth: true
            text: root.hasChat ? I18n.tr("chat.untitled") : I18n.tr("chat.new")
            elide: Text.ElideRight
            font.family: Theme.sans
            font.pixelSize: 15
            font.weight: Font.DemiBold
            color: Theme.text
        }

        // Panel toggle
        Rectangle {
            implicitWidth: panelRow.implicitWidth + 20
            implicitHeight: 30
            radius: Theme.radius
            color: appState.panelOpen ? Theme.accentSoft : (panelHover.hovered ? Theme.sunken : "transparent")
            Behavior on color { ColorAnimation { duration: 90 } }
            HoverHandler { id: panelHover; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: appState.panelOpen = !appState.panelOpen }
            ToolTip.visible: panelHover.hovered
            ToolTip.text: I18n.tr("topbar.panelLabel")
            ToolTip.delay: 500
            Row {
                id: panelRow
                anchors.centerIn: parent
                spacing: 6
                Icon {
                    anchors.verticalCenter: parent.verticalCenter
                    name: "panel"; size: 15
                    color: appState.panelOpen ? Theme.accent : Theme.subtle
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: I18n.tr("topbar.panel")
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontBody
                    color: appState.panelOpen ? Theme.accent : Theme.text
                }
            }
        }
    }
}
