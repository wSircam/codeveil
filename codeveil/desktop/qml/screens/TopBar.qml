import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"
import "dialogs"

// Top bar: side menu toggle, chat title (click to rename), panel toggle and the "..." menu of the open chat. Data comes from `chats`.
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
        // The timeline may already show the automatic title before `chats.current`
        // reloads: prefer it over an empty field.
        titleField.text = !chat.isNew ? (timeline.titleText || chat.title)
                          : (timeline.titleKey === "" ? timeline.titleText : "")
        editing = true
        titleField.forceActiveFocus()
        titleField.selectAll()
    }
    function finishRename(save) {
        if (!editing) return
        editing = false
        if (save) chats.rename(titleField.text)
    }
    Connections {
        target: chats
        function onActionFailed(action, err) {
            if (action === "archive" || action === "unarchive" || action === "load" || action === "rename" || action === "refresh") {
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
            Accessible.name: I18n.tr("topbar.menuLabel")
            onClicked: appState.toggleSideMenu()
        }

        // Where the chat lives: "Project > Subproject", or a subtle "No project"
        // chip. Click: "Move to..." (for the draft, where its first send saves it).
        Rectangle {
            id: placeChip
            objectName: "placeChip"
            readonly property string place: root.chat.isDraft ? chats.draftPlaceText
                                            : (chats.projectTree, chats.placeText(root.chat.projectId || "", root.chat.subprojectId || ""))
            readonly property string label: place !== "" ? place : I18n.tr("projects.noProject")
            visible: root.hasChat || root.chat.isDraft
            Layout.maximumWidth: 220
            implicitWidth: chipRow.implicitWidth + 16
            implicitHeight: 24
            radius: height / 2
            color: chipHover.hovered ? Theme.sunken : "transparent"
            border.color: place !== "" ? Theme.borderStrong : Theme.border
            border.width: activeFocus ? 2 : 1
            activeFocusOnTab: true
            Accessible.role: Accessible.Button
            Accessible.name: I18n.tr("projects.placeLabel", { place: placeChip.label })
            Accessible.onPressAction: chats.requestMove(root.chat.isDraft ? "" : root.chat.chatId)
            Keys.onReturnPressed: chats.requestMove(root.chat.isDraft ? "" : root.chat.chatId)
            Keys.onEnterPressed: chats.requestMove(root.chat.isDraft ? "" : root.chat.chatId)
            Keys.onSpacePressed: chats.requestMove(root.chat.isDraft ? "" : root.chat.chatId)
            HoverHandler { id: chipHover; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: chats.requestMove(root.chat.isDraft ? "" : root.chat.chatId) }
            ToolTip.visible: chipHover.hovered
            ToolTip.text: I18n.tr("projects.moveTitle")
            ToolTip.delay: 500
            Row {
                id: chipRow
                anchors.centerIn: parent
                width: Math.min(implicitWidth, placeChip.width - 16)
                spacing: 5
                Icon {
                    anchors.verticalCenter: parent.verticalCenter
                    name: "folder"
                    size: 12
                    color: Theme.subtle
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.min(implicitWidth, placeChip.Layout.maximumWidth - 40)
                    text: placeChip.label
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    font.family: Theme.sans
                    font.pixelSize: 11
                    color: placeChip.place !== "" ? Theme.text : Theme.subtle
                }
            }
        }

        // Title: click to rename (only a created, active chat); the goal of the
        // chat goes under it as a subtle secondary line.
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            // An archived chat says so here (read-only), before its goal.
            readonly property string subline: !root.hasChat ? ""
                : (root.chat.isArchived
                   ? I18n.tr("chat.archivedReadOnly") + (root.chat.goal ? " \u00b7 " + root.chat.goal : "")
                   : (root.chat.goal || ""))
            readonly property bool showGoal: subline !== "" && !root.editing

            Item {
                id: titleBox
                visible: !root.editing
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                anchors.verticalCenterOffset: parent.showGoal ? -7 : 0
                width: Math.min(titleText.implicitWidth, parent.width)
                height: titleText.implicitHeight
                activeFocusOnTab: root.chat.titleEditable
                Accessible.role: Accessible.Button
                Accessible.name: I18n.tr("chat.renameTitle")
                Accessible.description: titleText.text
                Accessible.onPressAction: root.startRename()
                Keys.onReturnPressed: root.startRename()
                Keys.onEnterPressed: root.startRename()
                Keys.onSpacePressed: root.startRename()

                Text {
                    id: titleText
                    width: parent.width
                    text: timeline.titleKey !== "" ? I18n.tr(timeline.titleKey)
                          : timeline.titleText + (timeline.titleTyping ? "\u258f" : "")
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    font.family: Theme.sans
                    font.pixelSize: 15
                    font.weight: Font.DemiBold
                    color: Theme.text
                }
                Rectangle {
                    visible: titleBox.activeFocus
                    anchors.fill: parent
                    anchors.margins: -3
                    radius: Theme.radius
                    color: "transparent"
                    border.color: Theme.accent
                    border.width: 2
                }
                HoverHandler { id: titleHover; enabled: root.chat.titleEditable; cursorShape: Qt.PointingHandCursor }
                TapHandler { enabled: root.chat.titleEditable; onTapped: root.startRename() }
                ToolTip.visible: titleHover.hovered && root.chat.titleEditable
                ToolTip.text: I18n.tr("chat.renameTitle")
                ToolTip.delay: 600
            }
            Text {
                id: goalText
                visible: parent.showGoal
                anchors.left: parent.left
                anchors.top: titleBox.bottom
                anchors.topMargin: 1
                width: parent.width
                text: parent.subline
                textFormat: Text.PlainText
                elide: Text.ElideRight
                font.family: Theme.sans
                font.pixelSize: 11
                color: Theme.subtle
                HoverHandler { id: goalHover }
                ToolTip.visible: goalHover.hovered && goalText.truncated
                ToolTip.text: parent.subline
                ToolTip.delay: 500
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

        // Panel toggle
        Rectangle {
            id: panelToggle
            implicitWidth: panelRow.implicitWidth + 20
            implicitHeight: 30
            radius: Theme.radius
            color: appState.panelOpen ? Theme.accentSoft : (panelHover.hovered ? Theme.sunken : "transparent")
            Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.hoverMs } }
            HoverHandler { id: panelHover; cursorShape: Qt.PointingHandCursor }
            TapHandler { onTapped: appState.togglePanel() }
            activeFocusOnTab: true
            Accessible.role: Accessible.Button
            Accessible.name: I18n.tr("topbar.panelLabel")
            Accessible.checkable: true
            Accessible.checked: appState.panelOpen
            Accessible.onPressAction: appState.togglePanel()
            Keys.onReturnPressed: appState.togglePanel()
            Keys.onEnterPressed: appState.togglePanel()
            Keys.onSpacePressed: appState.togglePanel()
            border.color: activeFocus ? Theme.accent : "transparent"
            border.width: 2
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
            // Shrinks and fades instead of vanishing, so the Context button
            // slides into its place (a new chat has no actions).
            readonly property bool wanted: root.hasChat && root.chat.menuItems.length > 0
            property real fold: wanted ? 1 : 0
            Behavior on fold { NumberAnimation { duration: Theme.animMs; easing.type: Theme.ease } }
            Layout.preferredWidth: implicitWidth * fold
            Layout.leftMargin: -parent.spacing * (1 - fold)
            opacity: fold
            clip: true
            visible: fold > 0
            enabled: wanted
            iconName: "more"
            tip: I18n.tr("menu.chatActions")
            Accessible.name: I18n.tr("menu.chatActions")
            onClicked: moreMenu.popup(width - moreMenu.implicitWidth, height + 2)
            ChatActionsMenu {
                id: moreMenu
                chatId: root.chat.chatId || ""
                chatTitle: root.chat.isNew ? "" : (root.chat.title || "")
                archived: !!root.chat.isArchived
                onEditRequested: (id) => editDialog.show(id)
                onDeleteRequested: (id, title) => deleteDialog.show(id, title)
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

    // While the title is being edited, a click anywhere outside the field saves
    // it (clicking an item that takes no focus would leave the field open).
    // The press still goes on to whatever was clicked.
    Item {
        parent: Overlay.overlay
        anchors.fill: parent
        z: -1
        visible: root.editing
        MouseArea {
            id: outside
            anchors.fill: parent
            onPressed: (mouse) => {
                const inField = titleField.contains(titleField.mapFromItem(outside, mouse.x, mouse.y))
                if (!inField) root.finishRename(true)
                mouse.accepted = false
            }
        }
    }

    EditChatDialog { id: editDialog }
    DeleteChatDialog { id: deleteDialog }
}
