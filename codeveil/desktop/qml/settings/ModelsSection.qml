import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// The models of a saved provider: summary rows with Edit / Remove, and one
// open editor (Save / Cancel) at a time.
ColumnLayout {
    id: root
    property string providerName: ""
    property var models: []
    property var activeEditor: null
    property string editingId: ""   // id of the model being edited ("" when none)
    property bool adding: false     // a new model is being typed
    property var flash: ({ id: "", n: 0 })
    property var pending: ({})

    Layout.fillWidth: true
    spacing: 8

    function dirty() { return activeEditor !== null && activeEditor.dirty() }
    function focusAdd() { addButton.forceActiveFocus(); return addButton }
    function focusEditor() { if (activeEditor) activeEditor.focusField("") }

    // Frees the place to open another editor: a clean one is closed, one with
    // changes warns and stays. Returns false when the caller must not go on.
    function release() {
        if (activeEditor === null) return true
        if (activeEditor.dirty()) {
            activeEditor.notify(I18n.tr("settings.model.saveFirst"), "error")
            activeEditor.focusField("")
            return false
        }
        closeEditor(false)
        return true
    }
    function openEditor(model) {
        if (!release()) return
        adding = model === null
        editingId = model === null ? "" : model.id
    }
    function closeEditor(focus) {
        adding = false
        editingId = ""
    }
    function saveEditor(editor) {
        const model = editor.read()
        const tag = SettingsText.newTag("model")
        pending[tag] = { editor: editor, id: model.id }
        editor.busy = true
        editor.notify(I18n.tr("settings.saving"), "busy")
        settings.saveModel(tag, root.providerName, editor.original, model)
    }

    Connections {
        target: settings
        function onDone(tag, result) {
            const item = root.pending[tag]
            if (!item) return
            delete root.pending[tag]
            if (item.kind === "remove") {
                if (result.ok) {
                    SettingsUi.status = I18n.tr("settings.model.removed", { name: item.id })
                        + (result.notices.length ? " " + SettingsText.notices(result.notices) : "")
                    addButton.forceActiveFocus()
                } else if (item.row) {
                    item.row.fail(SettingsText.text(result.message))
                }
                return
            }
            if (result.ok) {
                root.closeEditor(true)
                root.flash = { id: item.id, n: root.flash.n + 1 }
                if (result.notices.length) SettingsUi.status = SettingsText.notices(result.notices)
            } else if (item.editor) {
                item.editor.failed(result)
            }
        }
    }

    Repeater {
        model: root.models
        delegate: ColumnLayout {
            id: row
            required property var modelData
            readonly property bool editing: root.editingId === modelData.id
            function fail(text) { rowMessage.notify(text, "error"); editButton.forceActiveFocus() }

            Layout.fillWidth: true
            spacing: 6

            Loader {
                Layout.fillWidth: true
                active: row.editing
                visible: active
                sourceComponent: ModelEditor {
                    section: root
                    initial: row.modelData
                    original: row.modelData.id
                }
            }

            Rectangle {
                Layout.fillWidth: true
                visible: !row.editing
                implicitHeight: head.implicitHeight + 16
                radius: Theme.radius
                color: Theme.sunken
                RowLayout {
                    id: head
                    x: 10
                    y: 8
                    width: parent.width - 20
                    spacing: 8
                    // Name on top; id, reasoning display and effort below,
                    // smaller and grey.
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignVCenter
                        spacing: 2
                        Text {
                            objectName: "model-title-" + row.modelData.id
                            Layout.fillWidth: true
                            text: SettingsText.text(row.modelData.summary[0])
                            wrapMode: Text.WrapAnywhere
                            font.family: Theme.sans
                            font.pixelSize: Theme.fontBody
                            font.weight: Font.Medium
                            color: Theme.text
                        }
                        Text {
                            objectName: "model-details-" + row.modelData.id
                            Layout.fillWidth: true
                            visible: row.modelData.summary.length > 1
                            text: SettingsText.joined(row.modelData.summary.slice(1))
                            wrapMode: Text.WrapAnywhere
                            font.family: Theme.sans
                            font.pixelSize: Theme.fontSmall
                            color: Theme.subtle
                        }
                    }
                    AccentButton {
                        id: editButton
                        objectName: "edit-model-" + row.modelData.id
                        outlined: true
                        text: I18n.tr("common.edit")
                        Accessible.name: I18n.tr("settings.model.editLabel", { name: row.modelData.name || row.modelData.id })
                        onClicked: root.openEditor(row.modelData)
                    }
                    AccentButton {
                        id: removeButton
                        objectName: "remove-model-" + row.modelData.id
                        outlined: true
                        text: I18n.tr("common.remove")
                        Accessible.name: I18n.tr("settings.model.removeLabel", { name: row.modelData.name || row.modelData.id })
                        onClicked: {
                            if (!root.release()) return
                            if (root.models.length <= 1) {
                                rowMessage.notify(I18n.tr("settings.onlyModel"), "error")
                                return
                            }
                            confirm.show()
                        }
                    }
                }
            }
            ConfirmRow {
                id: confirm
                ident: "model-" + row.modelData.id
                text: I18n.tr("settings.model.removeConfirm", { name: row.modelData.name || row.modelData.id })
                onDismissed: removeButton.forceActiveFocus()
                onConfirmed: {
                    const tag = SettingsText.newTag("model")
                    root.pending[tag] = { kind: "remove", row: row, id: row.modelData.id }
                    rowMessage.notify(I18n.tr("settings.removing"), "busy")
                    settings.removeModel(tag, root.providerName, row.modelData.id)
                }
            }
            CardMessage { id: rowMessage; objectName: "model-message-" + row.modelData.id }
            Connections {
                target: root
                function onFlashChanged() {
                    if (root.flash.id === row.modelData.id) {
                        rowMessage.notify(I18n.tr("settings.savedCard"), "ok")
                        editButton.forceActiveFocus()
                    }
                }
            }
        }
    }

    Loader {
        Layout.fillWidth: true
        active: root.adding
        visible: active
        sourceComponent: ModelEditor {
            section: root
            initial: ({})
            original: ""
        }
    }
    Note { text: I18n.tr("settings.model.addNote") }
    AccentButton {
        id: addButton
        objectName: "add-model-button"
        outlined: true
        text: I18n.tr("settings.model.add")
        onClicked: root.openEditor(null)
    }
}
