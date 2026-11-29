import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// An open model row of a saved provider: fields with Save and Cancel.
Rectangle {
    id: root
    property var section            // the ModelsSection that owns this row
    property var initial: ({})
    property string original: ""    // id of the saved model, "" for a new one
    property bool busy: false
    property string pendingTag: ""

    function dirty() { return fields.dirty() }
    function focusField(id) { fields.focusField(id) }
    function notify(message, kind) { message_.notify(message, kind) }
    function failed(result) {
        busy = false
        message_.notify(SettingsText.text(result.message), "error")
        fields.focusField(result.field || "")
        if (result.field) fields.invalidField = result.field
    }

    Layout.fillWidth: true
    implicitHeight: col.implicitHeight + 20
    radius: Theme.radius
    color: Theme.sunken
    border.color: Theme.border
    Accessible.role: Accessible.Grouping
    Accessible.name: root.original !== "" ? I18n.tr("settings.model.editLabel", { name: root.original })
                                           : I18n.tr("settings.model.new")

    ColumnLayout {
        id: col
        x: 10
        y: 10
        width: parent.width - 20
        spacing: 8
        ModelFields {
            id: fields
            initial: root.initial
        }
        CardMessage { id: message_ }
        EditButtons {
            ident: "model-"
            what: root.original !== "" ? I18n.tr("settings.model.what", { name: root.original })
                                       : I18n.tr("settings.model.whatNew")
            busy: root.busy
            onSave: root.section.saveEditor(root)
            onCancel: root.section.closeEditor(true)
        }
    }

    Component.onCompleted: {
        section.activeEditor = root
        fields.focusField("")
    }
    Component.onDestruction: {
        if (section && section.activeEditor === root) section.activeEditor = null
    }
    function read() { return fields.read() }
}
