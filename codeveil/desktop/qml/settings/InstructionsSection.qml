import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// The system instructions sent to the model: one text per language, with a
// default that can be overridden and reset.
ColumnLayout {
    id: root
    objectName: "instructions-section"
    property string code: settings.languages.length > 0 ? settings.languages[Math.max(combo.currentIndex, 0)].code : "en"
    property var missing: []
    property bool saved: false

    Layout.fillWidth: true
    Layout.topMargin: 14
    spacing: 8

    function sync() {
        if (!area.activeFocus || !area.dirty) area.text = settings.instructionText(code)
        area.dirty = false
        missing = settings.instructionMissing(code)
    }
    Component.onCompleted: {
        for (let i = 0; i < settings.languages.length; i++)
            if (settings.languages[i].code === appState.language) combo.currentIndex = i
        sync()
    }
    onCodeChanged: { saved = false; sync() }

    Connections {
        target: settings
        function onInstructionsChanged() { root.sync() }
        function onDone(tag, result) {
            if (tag !== "instructions" || !result.ok) return
            root.missing = result.missing
            root.saved = true
        }
    }

    SectionTitle { text: I18n.tr("desktop.settings.instructions.title") }
    Note { text: I18n.tr("desktop.settings.instructions.note") }
    FieldLabel { text: I18n.tr("desktop.settings.instructions.language") }
    AppCombo {
        id: combo
        objectName: "instructions-language"
        implicitWidth: 220
        model: settings.languages.map(l => l.name)
        Accessible.name: I18n.tr("desktop.settings.instructions.language")
    }
    ScrollView {
        id: instructionsScroll
        Layout.fillWidth: true
        Layout.preferredHeight: 220
        ScrollBar.vertical: AppScrollBar { view: instructionsScroll }
        TextArea {
            id: area
            objectName: "instructions-text"
            property bool dirty: false
            color: Theme.text
            selectionColor: Theme.accent
            selectedTextColor: Theme.textOnAccent
            font.family: Theme.mono
            font.pixelSize: Theme.fontBody
            selectByMouse: true
            wrapMode: TextEdit.Wrap
            leftPadding: 10
            rightPadding: 10
            topPadding: 8
            bottomPadding: 8
            Accessible.name: I18n.tr("desktop.settings.instructions.title")
            onTextEdited: { dirty = true; root.saved = false }
            background: Rectangle {
                radius: Theme.radius
                color: Theme.panel
                border.width: area.activeFocus ? 2 : 1
                border.color: area.activeFocus ? Theme.accent : Theme.border
            }
        }
    }
    Note {
        objectName: "instructions-missing"
        visible: root.missing.length > 0
        color: Theme.error
        text: I18n.tr("desktop.settings.instructions.missing", { list: root.missing.join(" ") })
    }
    Note {
        visible: settings.instructionIsCustom(root.code) && root.missing.length === 0
        text: I18n.tr("desktop.settings.instructions.custom")
    }
    RowLayout {
        spacing: 8
        AccentButton {
            objectName: "instructions-save"
            text: I18n.tr("common.save")
            onClicked: settings.saveInstructions(root.code, area.text)
        }
        AccentButton {
            objectName: "instructions-reset"
            outlined: true
            text: I18n.tr("desktop.settings.instructions.reset")
            onClicked: { area.dirty = false; settings.resetInstructions(root.code) }
        }
        Text {
            visible: root.saved
            text: I18n.tr("desktop.settings.instructions.saved")
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }
        Item { Layout.fillWidth: true }
    }
}
