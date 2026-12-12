import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// The chat lists of the side menu as sections. With no section open it shows
// the entries (Chats, Archived; later Projects). Opening one slides to its
// list, with the section title pinned at the top and a back arrow. The open
// section (`chats.section`) is remembered, so a recent chat stays one click away.
Item {
    id: root
    clip: true
    readonly property bool inSection: chats.section !== ""
    readonly property string sectionTitle: chats.section === "archived"
        ? I18n.tr("desktop.rail.archived") : I18n.tr("sideMenu.chats")

    // Section entries.
    ColumnLayout {
        id: entries
        objectName: "sectionEntries"
        width: root.width
        x: root.inSection ? -root.width : 0
        visible: x > -root.width
        spacing: 4
        Behavior on x { NumberAnimation { duration: Theme.motion ? 220 : 0; easing.type: Easing.OutCubic } }

        NavItem {
            objectName: "sectionChats"
            Layout.fillWidth: true
            Layout.leftMargin: 8
            Layout.rightMargin: 8
            iconName: "chat"
            text: I18n.tr("desktop.sideMenu.section", { name: I18n.tr("sideMenu.chats"),
                                                         count: chats.chatCount })
            onClicked: chats.openSection("chats")
        }
        NavItem {
            objectName: "sectionArchived"
            Layout.fillWidth: true
            Layout.leftMargin: 8
            Layout.rightMargin: 8
            iconName: "archive"
            text: I18n.tr("desktop.sideMenu.section", { name: I18n.tr("desktop.rail.archived"),
                                                         count: chats.archivedCount })
            onClicked: chats.openSection("archived")
        }
    }

    // The open section: pinned title with a back arrow, then its list.
    Item {
        id: list
        objectName: "sectionList"
        width: root.width
        height: root.height
        x: root.inSection ? 0 : root.width
        visible: x < root.width
        Behavior on x { NumberAnimation { duration: Theme.motion ? 220 : 0; easing.type: Easing.OutCubic } }

        RowLayout {
            id: header
            x: 8
            width: parent.width - 16
            height: 36
            spacing: 4
            IconButton {
                objectName: "sectionBack"
                iconName: "back"
                tip: I18n.tr("desktop.sideMenu.back")
                onClicked: chats.showSections()
            }
            Text {
                Layout.fillWidth: true
                text: root.sectionTitle
                elide: Text.ElideRight
                Accessible.role: Accessible.Heading
                Accessible.name: text
                font.family: Theme.sans
                font.pixelSize: Theme.fontBody
                font.weight: Font.DemiBold
                color: Theme.text
            }
        }

        ChatListView {
            anchors.top: header.bottom
            anchors.bottom: parent.bottom
            width: parent.width
            archived: chats.section === "archived"
        }
    }
}
