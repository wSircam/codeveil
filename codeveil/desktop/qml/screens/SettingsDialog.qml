import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"
import "../settings"

// Modal settings with vertical tabs (horizontal when narrow). Opened and
// closed through appState.settingsOpen; the section comes from
// appState.settingsTab (-1: the last one used). There is no global Save:
// provider and model cards save themselves with their own buttons and the
// loose fields autosave (see the bridge `settings`).
Popup {
    id: dlg
    objectName: "settingsDialog"
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    padding: 0
    focus: true
    readonly property var fit: settings.fitSize(parent.width, parent.height)
    width: fit.width
    height: fit.height
    closePolicy: Popup.NoAutoClose

    readonly property bool narrow: width < 640
    property int tab: 0
    property bool discardVisible: false
    property string discardWhat: ""

    function selectTab(index, focusTab) {
        const count = settings.sections.length
        tab = Math.max(0, Math.min(count - 1, index))
        appState.lastSettingsTab = tab
        if (focusTab) tabs.forceActiveFocus()
    }
    // Saves what was typed, then closes unless a card has unsaved changes
    // (then it warns inside the dialog). Returns true when it closes.
    function requestClose() {
        SettingsUi.flushRequested()
        const pending = providersPage.unsaved()
        if (pending) {
            discardWhat = pending.what
            discardVisible = true
            keepButton.forceActiveFocus()
            return false
        }
        discardVisible = false
        dlg.close()
        return true
    }
    function keepEditing() {
        discardVisible = false
        providersPage.focusUnsaved()
    }
    function discard() {
        discardVisible = false
        providersPage.reset()
        dlg.close()
    }

    Connections {
        target: appState
        function onSettingsOpenChanged() {
            if (appState.settingsOpen) {
                if (dlg.opened) return
                SettingsUi.reset()
                providersPage.reset()
                providersPage.target = appState.takeSettingsTarget()
                dlg.discardVisible = false
                dlg.selectTab(appState.settingsTab >= 0 ? appState.settingsTab : appState.lastSettingsTab, false)
                dlg.open()
            } else if (dlg.opened && !dlg.requestClose()) {
                appState.settingsOpen = true
            }
        }
        function onSettingsTabChanged() {
            if (dlg.opened && appState.settingsTab >= 0) dlg.selectTab(appState.settingsTab, false)
        }
    }
    Connections {
        target: settings
        function onLoadFailed(error) { SettingsUi.error = SettingsText.text(error) }
        // An error of a loose field that points to another section.
        function onDone(tag, result) {
            if (tag !== "dialog") return
            SettingsUi.error = SettingsText.text(result.message)
            if (result.target && result.target.tab !== undefined) dlg.selectTab(result.target.tab, false)
        }
    }
    onOpened: tabs.forceActiveFocus()
    onClosed: {
        appState.settingsOpen = false
        SettingsUi.clearKeys()  // no key is left typed in the page
    }

    // Esc closes the notice if it is open, otherwise it tries to close.
    contentItem: FocusScope {
        focus: true
        Keys.onEscapePressed: (event) => {
            if (dlg.discardVisible) dlg.keepEditing()
            else dlg.requestClose()
            event.accepted = true
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            // Title bar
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
                    Accessible.role: Accessible.Heading
                }
                IconButton {
                    iconName: "close"
                    tip: I18n.tr("common.close")
                    Accessible.name: I18n.tr("settings.closeLabel")
                    onClicked: dlg.requestClose()
                }
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }

            GridLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                columns: dlg.narrow ? 1 : 2
                columnSpacing: 0
                rowSpacing: 0

                // Section tabs
                Rectangle {
                    Layout.fillWidth: dlg.narrow
                    Layout.fillHeight: !dlg.narrow
                    Layout.preferredWidth: dlg.narrow ? -1 : 230
                    Layout.preferredHeight: dlg.narrow ? 46 : -1
                    color: Theme.panel
                    Rectangle {
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        width: dlg.narrow ? parent.width : 1
                        height: dlg.narrow ? 1 : parent.height
                        color: Theme.border
                    }
                    ListView {
                        id: tabs
                        anchors.fill: parent
                        anchors.margins: 8
                        orientation: dlg.narrow ? ListView.Horizontal : ListView.Vertical
                        spacing: 2
                        clip: true
                        interactive: dlg.narrow
                        model: settings.sections
                        currentIndex: dlg.tab
                        keyNavigationEnabled: false
                        activeFocusOnTab: true
                        Accessible.role: Accessible.PageTabList
                        Accessible.name: I18n.tr("settings.sectionsLabel")
                        Keys.onPressed: (event) => {
                            const names = {}
                            names[Qt.Key_Left] = "ArrowLeft"
                            names[Qt.Key_Right] = "ArrowRight"
                            names[Qt.Key_Up] = "ArrowUp"
                            names[Qt.Key_Down] = "ArrowDown"
                            names[Qt.Key_Home] = "Home"
                            names[Qt.Key_End] = "End"
                            const name = names[event.key]
                            if (name === undefined) return
                            const target = settings.nextSection(dlg.tab, settings.sections.length, name)
                            if (target >= 0) dlg.selectTab(target, false)
                            event.accepted = true
                        }
                        delegate: Rectangle {
                            id: tabItem
                            required property string modelData
                            required property int index
                            readonly property bool selected: dlg.tab === index
                            width: dlg.narrow ? label.implicitWidth + 28 : ListView.view.width
                            height: 34
                            radius: Theme.radius
                            color: selected ? Theme.accentSoft : (hover.hovered ? Theme.sunken : "transparent")
                            border.width: tabs.activeFocus && selected ? 2 : 0
                            border.color: Theme.accent
                            Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.fastMs } }
                            Accessible.role: Accessible.PageTab
                            Accessible.name: label.text
                            Accessible.selected: selected
                            HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
                            TapHandler { onTapped: dlg.selectTab(tabItem.index, true) }
                            Text {
                                id: label
                                anchors.verticalCenter: parent.verticalCenter
                                x: 10
                                width: Math.min(implicitWidth, parent.width - 20)
                                elide: Text.ElideRight
                                text: I18n.tr("settings." + tabItem.modelData + ".title")
                                font.family: Theme.sans
                                font.pixelSize: Theme.fontBody
                                font.weight: tabItem.selected ? Font.Medium : Font.Normal
                                color: tabItem.selected ? Theme.accent : Theme.text
                            }
                        }
                    }
                }

                // Section content
                StackLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: dlg.tab
                    ProvidersPage { id: providersPage }
                    NetworkPage {}
                    ChatsPage {}
                    AppearancePage {}
                    PrivacyPage {}
                    AboutPage {}
                }
            }

            // Unsaved card on close
            Rectangle {
                Layout.fillWidth: true
                visible: dlg.discardVisible
                implicitHeight: discardFlow.implicitHeight + 20
                color: Theme.accentSoft
                Rectangle { width: parent.width; height: 1; color: Theme.border }
                Accessible.role: Accessible.Grouping
                Accessible.name: I18n.tr("settings.discard.label")
                Flow {
                    id: discardFlow
                    x: 16
                    y: 10
                    width: parent.width - 32
                    spacing: 8
                    Text {
                        width: Math.max(160, discardFlow.width - keepButton.width - discardButton.width - 16)
                        height: keepButton.height
                        verticalAlignment: Text.AlignVCenter
                        wrapMode: Text.Wrap
                        text: I18n.tr("settings.discard.text", { what: dlg.discardWhat })
                        font.family: Theme.sans
                        font.pixelSize: Theme.fontBody
                        color: Theme.text
                    }
                    AccentButton {
                        id: keepButton
                        objectName: "keep-editing-button"
                        text: I18n.tr("settings.discard.keepEditing")
                        onClicked: dlg.keepEditing()
                    }
                    DangerButton {
                        id: discardButton
                        objectName: "discard-button"
                        text: I18n.tr("settings.discard.discard")
                        onClicked: dlg.discard()
                    }
                }
            }

            // Footer: status, error, Close
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: footer.implicitHeight + 24
                color: Theme.panel
                radius: Theme.radiusLarge
                Rectangle { width: parent.width; height: parent.radius; color: parent.color }
                Rectangle { width: parent.width; height: 1; color: Theme.border }
                RowLayout {
                    id: footer
                    x: 16
                    y: 12
                    width: parent.width - 32
                    spacing: 12
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Text {
                            Layout.fillWidth: true
                            visible: settings.loading
                            text: I18n.tr("common.loading")
                            font.family: Theme.sans
                            font.pixelSize: Theme.fontSmall
                            color: Theme.subtle
                        }
                        Text {
                            Layout.fillWidth: true
                            visible: text !== ""
                            text: SettingsUi.status
                            wrapMode: Text.Wrap
                            font.family: Theme.sans
                            font.pixelSize: Theme.fontSmall
                            color: Theme.subtle
                            Accessible.role: Accessible.StaticText
                            Accessible.name: text
                        }
                        Text {
                            Layout.fillWidth: true
                            visible: text !== ""
                            text: SettingsUi.error
                            wrapMode: Text.Wrap
                            font.family: Theme.sans
                            font.pixelSize: Theme.fontSmall
                            font.weight: Font.DemiBold
                            color: Theme.error
                            Accessible.role: Accessible.AlertMessage
                            Accessible.name: text
                        }
                    }
                    AccentButton {
                        text: I18n.tr("common.close")
                        onClicked: dlg.requestClose()
                    }
                }
            }
        }
    }

    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; easing.type: Theme.ease; duration: Theme.animMs }
        NumberAnimation { property: "scale"; from: 0.97; to: 1; duration: Theme.animMs; easing.type: Theme.ease }
    }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; easing.type: Theme.easeExit; duration: Theme.animMs } }
    Overlay.modal: Rectangle { color: "#66000000" }
    background: Rectangle {
        radius: Theme.radiusLarge
        color: Theme.bg
        border.color: Theme.border
    }
}
