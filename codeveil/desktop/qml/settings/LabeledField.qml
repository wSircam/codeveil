import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// A label over a text field. `invalid` paints the border with the error color.
ColumnLayout {
    id: root
    property string label: ""
    property alias text: field.text
    property alias placeholderText: field.placeholderText
    property alias input: field
    property alias echoMode: field.echoMode
    property alias validator: field.validator
    property bool mono: false
    property bool invalid: false
    signal edited()
    signal accepted()

    Layout.fillWidth: true
    spacing: 4

    FieldLabel { text: root.label; visible: root.label !== "" }
    AppField {
        id: field
        Layout.fillWidth: true
        mono: root.mono
        Accessible.name: root.label
        onTextEdited: root.edited()
        onAccepted: root.accepted()
        background: Rectangle {
            radius: Theme.radius
            color: Theme.panel
            border.width: field.activeFocus || root.invalid ? 2 : 1
            border.color: root.invalid ? Theme.error
                : (field.activeFocus ? Theme.accent : (field.hovered ? Theme.subtle : Theme.borderStrong))
        }
    }
}
