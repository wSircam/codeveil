import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// The chats of the side menu as an accordion of three groups, "Projects"
// (the project tree), "Recent" (every chat, newest first, open by default)
// and "Archived": at most one is open. Clicking a closed group opens it and
// closes the others; clicking the open one closes it. The headers below the
// open list follow it and, when the list is longer than the column, stay
// pinned at the bottom (above Usage). Remembered: chats.archivedExpanded and
// the "menu.recentOpen" and "menu.projectsOpen" flags.
ColumnLayout {
    id: root
    spacing: 0

    property bool projectsOpen: chats.uiFlag("menu.projectsOpen", false) && !chats.archivedExpanded
    property bool recentOpen: chats.uiFlag("menu.recentOpen", true) && !chats.archivedExpanded
                              && !projectsOpen
    readonly property bool archivedOpen: chats.archivedExpanded

    function setProjects(open) {
        root.projectsOpen = open
        chats.setUiFlag("menu.projectsOpen", open)
    }
    function setRecent(open) {
        root.recentOpen = open
        chats.setUiFlag("menu.recentOpen", open)
    }
    function toggleProjects() {
        const open = !root.projectsOpen
        if (open) { chats.archivedExpanded = false; root.setRecent(false) }
        root.setProjects(open)
    }
    function toggleRecent() {
        const open = !root.recentOpen
        if (open) { chats.archivedExpanded = false; root.setProjects(false) }
        root.setRecent(open)
    }
    function toggleArchived() {
        const open = !root.archivedOpen
        if (open) { root.setRecent(false); root.setProjects(false) }
        chats.archivedExpanded = open
    }
    // The rail's Archived button opens the group from outside.
    Connections {
        target: chats
        function onArchivedExpandedChanged() {
            if (chats.archivedExpanded) {
                if (root.recentOpen) root.setRecent(false)
                if (root.projectsOpen) root.setProjects(false)
            }
        }
        // A chat started from a project, or moved into one: show it there.
        function onProjectDialogRequested(mode, projectId, subprojectId) {
            if (mode === "newProject" && !root.projectsOpen) root.toggleProjects()
        }
    }

    // Height the open list may take: the column minus both headers.
    readonly property real room: Math.max(0, root.height - projectsHeader.height - recentHeader.height
                                             - archivedHeader.height - 12)

    component GroupHeader: Rectangle {
        id: header
        property string iconName: ""
        property string label: ""
        property bool open: false
        signal toggled()
        Layout.fillWidth: true
        Layout.leftMargin: 8
        Layout.rightMargin: 8
        implicitHeight: 34
        radius: Theme.radius
        color: hov.hovered ? Theme.sunken : "transparent"
        Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.hoverMs } }
        border.width: activeFocus ? 2 : 0
        border.color: Theme.focusRing
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: header.label
        Accessible.checkable: true
        Accessible.checked: header.open
        Accessible.onPressAction: header.toggled()
        Keys.onReturnPressed: header.toggled()
        Keys.onEnterPressed: header.toggled()
        Keys.onSpacePressed: header.toggled()
        HoverHandler { id: hov; cursorShape: Qt.PointingHandCursor }
        TapHandler { onTapped: header.toggled() }
        Row {
            anchors.verticalCenter: parent.verticalCenter
            x: 8
            spacing: 8
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                name: "chevronRight"
                size: 12
                color: Theme.subtle
                rotation: header.open ? 90 : 0
                Behavior on rotation { NumberAnimation { duration: Theme.animMs; easing.type: Theme.ease } }
            }
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                name: header.iconName
                size: 14
                color: Theme.subtle
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: header.label
                font.family: Theme.sans
                font.pixelSize: Theme.fontBody
                font.weight: header.open ? Font.Medium : Font.Normal
                color: Theme.text
            }
        }
    }

    GroupHeader {
        id: projectsHeader
        objectName: "projectsToggle"
        Layout.topMargin: 2
        iconName: "folder"
        label: I18n.tr("desktop.sideMenu.section", { name: I18n.tr("projects.title"),
                                                     count: chats.projectCount })
        open: root.projectsOpen
        onToggled: root.toggleProjects()
    }

    ProjectTreeView {
        id: projectList
        objectName: "projectTree"
        Layout.fillWidth: true
        Layout.preferredHeight: root.projectsOpen ? Math.min(contentHeight, root.room) : 0
        Behavior on Layout.preferredHeight {
            NumberAnimation { duration: Theme.slideMs; easing.type: Theme.ease }
        }
        visible: Layout.preferredHeight > 0
    }

    GroupHeader {
        id: recentHeader
        objectName: "recentToggle"
        Layout.topMargin: 2
        iconName: "chat"
        label: I18n.tr("desktop.sideMenu.section", { name: I18n.tr("sideMenu.recents"),
                                                     count: chats.chatCount })
        open: root.recentOpen
        onToggled: root.toggleRecent()
    }

    ChatListView {
        id: recentList
        objectName: "recentsList"
        Layout.fillWidth: true
        Layout.preferredHeight: root.recentOpen ? Math.min(contentHeight, root.room) : 0
        Behavior on Layout.preferredHeight {
            NumberAnimation { duration: Theme.slideMs; easing.type: Theme.ease }
        }
        visible: Layout.preferredHeight > 0
        archived: false
    }

    GroupHeader {
        id: archivedHeader
        objectName: "archivedToggle"
        Layout.topMargin: 2
        iconName: "archive"
        label: I18n.tr("desktop.sideMenu.section", { name: I18n.tr("desktop.rail.archived"),
                                                     count: chats.archivedCount })
        open: root.archivedOpen
        onToggled: root.toggleArchived()
    }

    ChatListView {
        id: archivedList
        objectName: "archivedList"
        Layout.fillWidth: true
        Layout.preferredHeight: root.archivedOpen ? Math.min(contentHeight, root.room) : 0
        Behavior on Layout.preferredHeight {
            NumberAnimation { duration: Theme.slideMs; easing.type: Theme.ease }
        }
        visible: Layout.preferredHeight > 0
        archived: true
    }

    // Free space goes below the groups: a short list keeps Archived right
    // under its last chat.
    Item { Layout.fillHeight: true }
}
