import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// The chats of the side menu, always in view: "Recent" (newest first, the
// open chat highlighted) and, pinned at the bottom, the collapsible
// "Archived (N)" group (`chats.archivedExpanded`, remembered). Projects will
// join later as their own group.
ColumnLayout {
    id: root
    spacing: 0

    Text {
        objectName: "recentsTitle"
        Layout.fillWidth: true
        Layout.leftMargin: 18
        Layout.topMargin: 6
        Layout.bottomMargin: 4
        text: I18n.tr("sideMenu.recents")
        Accessible.role: Accessible.Heading
        Accessible.name: text
        font.family: Theme.sans
        font.pixelSize: 11
        font.weight: Font.DemiBold
        font.letterSpacing: 0.4
        color: Theme.subtle
    }

    ChatListView {
        objectName: "recentsList"
        Layout.fillWidth: true
        Layout.fillHeight: true
        archived: false
    }

    // "Archived (N)": click to fold or unfold the archived chats.
    Rectangle {
        id: archivedHeader
        objectName: "archivedToggle"
        Layout.fillWidth: true
        Layout.leftMargin: 8
        Layout.rightMargin: 8
        Layout.topMargin: 4
        implicitHeight: 34
        radius: Theme.radius
        color: archHover.hovered ? Theme.sunken : "transparent"
        Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.hoverMs } }
        border.width: activeFocus ? 2 : 0
        border.color: Theme.focusRing
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: archivedLabel.text
        Accessible.checkable: true
        Accessible.checked: chats.archivedExpanded
        function toggle() { chats.archivedExpanded = !chats.archivedExpanded }
        Accessible.onPressAction: toggle()
        Keys.onReturnPressed: toggle()
        Keys.onEnterPressed: toggle()
        Keys.onSpacePressed: toggle()
        HoverHandler { id: archHover; cursorShape: Qt.PointingHandCursor }
        TapHandler { onTapped: archivedHeader.toggle() }

        Row {
            anchors.verticalCenter: parent.verticalCenter
            x: 8
            spacing: 8
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                name: "chevronRight"
                size: 12
                color: Theme.subtle
                rotation: chats.archivedExpanded ? 90 : 0
                Behavior on rotation { NumberAnimation { duration: Theme.animMs; easing.type: Theme.ease } }
            }
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                name: "archive"
                size: 14
                color: Theme.subtle
            }
            Text {
                id: archivedLabel
                anchors.verticalCenter: parent.verticalCenter
                text: I18n.tr("desktop.sideMenu.section", { name: I18n.tr("desktop.rail.archived"),
                                                             count: chats.archivedCount })
                font.family: Theme.sans
                font.pixelSize: Theme.fontBody
                color: Theme.text
            }
        }
    }

    ChatListView {
        id: archivedList
        objectName: "archivedList"
        Layout.fillWidth: true
        // Up to about half of the column; it slides open and closed.
        Layout.preferredHeight: chats.archivedExpanded
            ? Math.min(contentHeight, Math.max(120, root.height * 0.45)) : 0
        Behavior on Layout.preferredHeight {
            NumberAnimation { duration: Theme.slideMs; easing.type: Theme.ease }
        }
        visible: Layout.preferredHeight > 0
        archived: true
    }
}
