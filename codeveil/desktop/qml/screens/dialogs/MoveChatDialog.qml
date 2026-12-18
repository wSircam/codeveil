import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../theme"
import "../../components"

// "Move to...": pick the project (or subproject, or none) a chat lives in.
// chatId "" is the draft: the choice says where its first send saves it.
// Opened through chats.requestMove (chats.moveDialogRequested).
Popup {
    id: dlg
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    width: 380
    padding: 20
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    property string chatId: ""
    property var targets: []
    property string projectId: ""
    property string subprojectId: ""
    property var error: null
    property bool busy: false

    function show(id) {
        chatId = id
        const place = id === "" ? appState.draftPlace : chats.placeOf(id)
        // A new model resets the list to its first row (which picks it):
        // set the chat's own place after it.
        targets = chats.moveTargets()
        let at = 0
        for (let i = 0; i < targets.length; i++) {
            if (targets[i].projectId === (place.projectId || "")
                    && targets[i].subprojectId === (place.subprojectId || "")) {
                at = i
                break
            }
        }
        list.currentIndex = at
        pick(targets[at])
        error = null
        busy = false
        open()
        list.forceActiveFocus()
    }
    function pick(target) {
        projectId = target.projectId
        subprojectId = target.subprojectId
    }
    function save() {
        if (chatId === "") {
            chats.moveDraft(projectId, subprojectId)
            close()
            return
        }
        busy = true
        error = null
        chats.moveChat(chatId, projectId, subprojectId)
    }

    Connections {
        target: chats
        function onActionDone(action) { if (action === "move" && dlg.busy) { dlg.busy = false; dlg.close() } }
        function onActionFailed(action, err) { if (action === "move" && dlg.busy) { dlg.busy = false; dlg.error = err } }
    }

    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; easing.type: Theme.ease; duration: Theme.animMs } }
    Overlay.modal: Rectangle { color: "#66000000" }
    background: Rectangle {
        radius: Theme.radiusLarge
        color: Theme.panel
        border.color: Theme.border
    }

    contentItem: ColumnLayout {
        spacing: 10
        Text {
            text: I18n.tr("projects.moveTitle")
            font.family: Theme.sans
            font.pixelSize: 16
            font.weight: Font.DemiBold
            color: Theme.text
        }
        Text {
            Layout.fillWidth: true
            visible: dlg.targets.length <= 1
            wrapMode: Text.WordWrap
            text: I18n.tr("projects.moveNone")
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(list.contentHeight + 8, 300)
            radius: Theme.radius
            color: "transparent"
            border.color: Theme.border

            ListView {
                id: list
                objectName: "moveTargets"
                anchors.fill: parent
                anchors.margins: 4
                clip: true
                model: dlg.targets
                keyNavigationEnabled: true
                activeFocusOnTab: true
                ScrollBar.vertical: AppScrollBar {}
                Accessible.role: Accessible.List
                Accessible.name: I18n.tr("projects.moveTitle")
                onCurrentIndexChanged: if (currentIndex >= 0 && currentIndex < dlg.targets.length) dlg.pick(dlg.targets[currentIndex])
                Keys.onReturnPressed: dlg.save()
                Keys.onEnterPressed: dlg.save()
                delegate: Rectangle {
                    id: option
                    required property var modelData
                    required property int index
                    readonly property bool chosen: modelData.projectId === dlg.projectId
                                                   && modelData.subprojectId === dlg.subprojectId
                    width: ListView.view.width
                    implicitHeight: 32
                    radius: Theme.radius
                    color: chosen ? Theme.accentSoft : (optionHover.hovered ? Theme.sunken : "transparent")
                    border.width: list.activeFocus && list.currentIndex === index ? 2 : 0
                    border.color: Theme.focusRing
                    Accessible.role: Accessible.RadioButton
                    Accessible.name: option.label
                    Accessible.checked: option.chosen
                    readonly property string label: modelData.projectId === "" ? I18n.tr("projects.noProject") : modelData.name
                    HoverHandler { id: optionHover; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: { list.currentIndex = option.index; dlg.pick(option.modelData) } }
                    TapHandler { acceptedButtons: Qt.LeftButton; onDoubleTapped: { dlg.pick(option.modelData); dlg.save() } }
                    Row {
                        anchors.verticalCenter: parent.verticalCenter
                        x: 10 + 18 * (option.modelData.depth || 0)
                        spacing: 8
                        Icon {
                            anchors.verticalCenter: parent.verticalCenter
                            name: option.modelData.projectId === "" ? "close"
                                  : (option.modelData.depth > 0 ? "subfolder" : "folder")
                            size: 14
                            color: option.chosen ? Theme.accent : Theme.subtle
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: option.label
                            textFormat: Text.PlainText
                            font.family: Theme.sans
                            font.pixelSize: Theme.fontBody
                            font.weight: option.chosen ? Font.Medium : Font.Normal
                            color: Theme.text
                        }
                    }
                    Icon {
                        visible: option.chosen
                        anchors.right: parent.right
                        anchors.rightMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        name: "check"
                        size: 14
                        color: Theme.accent
                    }
                }
            }
        }
        ErrorText { Layout.fillWidth: true; error: dlg.error }
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 6
            spacing: 8
            AccentButton {
                outlined: true
                iconName: "plus"
                text: I18n.tr("projects.new")
                onClicked: { dlg.close(); chats.requestProjectDialog("newProject", "", "") }
            }
            Item { Layout.fillWidth: true }
            AccentButton { outlined: true; text: I18n.tr("common.cancel"); onClicked: dlg.close() }
            AccentButton { text: I18n.tr("projects.move"); enabled: !dlg.busy; onClicked: dlg.save() }
        }
    }
}
