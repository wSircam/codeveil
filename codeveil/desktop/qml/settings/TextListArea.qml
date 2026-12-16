import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// A list of lines (one term per line) that saves itself while typing and
// when it loses the focus.
ColumnLayout {
    id: root
    objectName: fieldId
    property alias text: area.text
    property alias input: area
    property string fieldId: ""
    property string label: ""
    property string note: ""
    property string placeholder: ""  // example lines shown while the field is empty
    property string value: ""        // the saved lines, joined with line breaks

    function save() {
        delay.stop()
        settings.autosaveField(fieldId, area.text)
    }
    // Shows the saved lines unless the human is typing.
    function sync() { if (!area.activeFocus) area.text = value }
    onValueChanged: sync()
    Component.onCompleted: sync()

    Layout.fillWidth: true
    spacing: 4

    Connections {
        target: SettingsUi
        function onFlushRequested() { root.save() }
    }
    Connections {
        target: settings
        function onFieldStatus(id, kind, message) {
            // The lists come back as the service left them (no repeats or comments).
            if (id === root.fieldId && kind === "ok") root.sync()
        }
    }
    Timer {
        id: delay
        interval: settings.textDelayMs
        onTriggered: root.save()
    }

    FieldLabel { text: root.label }
    ScrollView {
        id: listScroll
        Layout.fillWidth: true
        Layout.preferredHeight: 130
        ScrollBar.vertical: AppScrollBar { view: listScroll }
        TextArea {
            id: area
            color: Theme.text
            selectionColor: Theme.accent
            selectedTextColor: Theme.textOnAccent
            font.family: Theme.mono
            font.pixelSize: Theme.fontBody
            selectByMouse: true
            wrapMode: TextEdit.NoWrap
            leftPadding: 10
            rightPadding: 10
            topPadding: 8
            bottomPadding: 8
            Accessible.name: root.label
            placeholderText: root.placeholder
            placeholderTextColor: Theme.placeholder
            font.italic: text.length === 0
            onTextChanged: if (activeFocus) delay.restart()
            onActiveFocusChanged: if (!activeFocus) root.save()
            background: Rectangle {
                radius: Theme.radius
                color: Theme.panel
                border.width: area.activeFocus || indicator.invalid ? 2 : 1
                border.color: indicator.invalid ? Theme.error : (area.activeFocus ? Theme.accent : Theme.borderStrong)
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 10
        Note { text: root.note }
        FieldIndicator {
            id: indicator
            Layout.alignment: Qt.AlignTop
            fieldId: root.fieldId
        }
    }
}
