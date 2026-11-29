import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// A number that saves itself when the field is left (or Enter is pressed).
ColumnLayout {
    id: root
    objectName: fieldId
    property string fieldId: ""
    property string label: ""
    property string value: ""        // the saved value, as text
    property alias text: field.text
    property alias input: field.input

    function save() {
        // Nothing typed since the saved value: nothing to save or to flag.
        if (field.text.trim() === value.trim()) {
            if (indicator.invalid) indicator.reset()
            return
        }
        settings.autosaveField(fieldId, field.text)
    }
    // Shows the saved value unless the human is typing.
    function sync() { if (!field.input.activeFocus) field.text = value }
    onValueChanged: sync()
    Component.onCompleted: sync()

    Layout.fillWidth: true
    spacing: 4

    Connections {
        target: SettingsUi
        function onFlushRequested() { root.save() }
    }

    FieldLabel { text: root.label }
    RowLayout {
        Layout.fillWidth: true
        spacing: 10
        LabeledField {
            id: field
            Layout.fillWidth: false
            Layout.preferredWidth: 150
            invalid: indicator.invalid
            validator: RegularExpressionValidator { regularExpression: /[0-9]*\.?[0-9]*/ }
            onEdited: if (indicator.invalid) indicator.reset()
            Component.onCompleted: input.editingFinished.connect(root.save)
        }
        FieldIndicator {
            id: indicator
            Layout.fillWidth: true
            fieldId: root.fieldId
        }
    }
}
