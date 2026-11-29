import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"
import "dialogs"

// Top bar: side menu toggle, chat title (click to rename), profile badge,
// Panel toggle and the "..." menu of the open chat. Data comes from `chats`.
Rectangle {
    id: root
    color: Theme.bg
    implicitHeight: 46

    readonly property var chat: chats.current
    readonly property bool hasChat: !chat.isDraft && !!chat.chatId
    property bool editing: false
    property var actionError: null

    function startRename() {
        if (!chat.titleEditable) return
        titleField.text = chat.isNew ? "" : (timeline.titleText || chat.title)
        editing = true
        titleField.forceActiveFocus()
        titleField.selectAll()
    }
    function finishRename(save) {
        if (!editing) return
        editing = false
        if (save) chats.rename(titleField.text)
    }
    function runMenu(id) {
        if (id === "edit") editDialog.show()
        else if (id === "archive") chats.archive()
        else if (id === "unarchive") chats.unarchive()
        else if (id === "delete") deleteDialog.show()
    }

    Connections {
        target: chats
        function onActionFailed(action, err) {
            if (action === "archive" || action === "unarchive" || action === "load" || action === "edit" && !editDialog.opened) {
                root.actionError = err
                errorTimer.restart()
            }
        }
    }
    Timer { id: errorTimer; interval: 6000; onTriggered: root.actionError = null }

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
            onClicked: appState.toggleSideMenu()
        }

        // Title: click to rename (only a created, active chat).
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            Text {
                id: titleText
                visible: !root.editing
                anchors.verticalCenter: parent.verticalCenter
                width: Math.min(implicitWidth, parent.width)
                text: timeline.titleKey !== "" ? I18n.tr(timeline.titleKey)
                      : timeline.titleText + (timeline.titleTyping ? "\u258f" : "")
                elide: Text.ElideRight
                font.family: Theme.sans
                font.pixelSize: 15
                font.weight: Font.DemiBold
                color: Theme.text
                Accessible.name: I18n.tr("chat.titleLabel")
                HoverHandler { id: titleHover; enabled: root.chat.titleEditable; cursorShape: Qt.PointingHandCursor }
                TapHandler { enabled: root.chat.titleEditable; onTapped: root.startRename() }
                ToolTip.visible: titleHover.hovered && root.chat.titleEditable
                ToolTip.text: I18n.tr("chat.renameTitle")
                ToolTip.delay: 600
            }
            AppField {
                id: titleField
                visible: root.editing
                anchors.verticalCenter: parent.verticalCenter
                width: Math.min(340, parent.width)
                implicitHeight: 30
                Accessible.name: I18n.tr("chat.titleLabel")
                onAccepted: root.finishRename(true)
                Keys.onEscapePressed: root.finishRename(false)
                onActiveFocusChanged: if (!activeFocus) root.finishRename(true)
            }
        }

        Badge { visible: root.chat.profile !== undefined && root.chat.profile !== ""; text: root.chat.profile || "" }

        // Panel toggle
        Rectangle {
            implicitWidth: panelRow.implicitWidth + 20
            implicitHeight: 30
            radius: Theme.radius
            color: appState.panelOpen ? Theme.accentSoft : (panelHover.hovered ? Theme.sunken : "transparent")
            Behavior on color { ColorAnimation { duration: 90 } }
            HoverHandler { id: panelHover; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: appState.togglePanel() }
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

        IconButton {
            id: moreButton
            visible: root.hasChat && root.chat.menuItems.length > 0
            iconName: "more"
            tip: I18n.tr("menu.chatActions")
            onClicked: moreMenu.popup(width - moreMenu.implicitWidth, height + 2)
            AppMenu {
                id: moreMenu
                Repeater {
                    model: root.chat.menuItems || []
                    delegate: AppMenuItem {
                        required property var modelData
                        text: I18n.tr(modelData.labelKey)
                        onTriggered: root.runMenu(modelData.id)
                    }
                }
            }
        }
    }

    // Error of a top bar action (archive, load...). Translated; provider errors verbatim.
    Rectangle {
        visible: root.actionError !== null
        anchors.top: parent.bottom
        anchors.right: parent.right
        anchors.margins: 8
        z: 10
        width: Math.min(360, errorLabel.implicitWidth + 24)
        height: errorLabel.implicitHeight + 16
        radius: Theme.radius
        color: Theme.panel
        border.color: Theme.error
        ErrorText {
            id: errorLabel
            anchors.fill: parent
            anchors.margins: 8
            error: root.actionError
        }
    }

    EditChatDialog { id: editDialog }
    DeleteChatDialog { id: deleteDialog }
}
