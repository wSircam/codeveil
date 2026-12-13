import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Id, display name and reasoning (display and effort) of a model.
ColumnLayout {
    id: root
    property var initial: ({})  // {id, displayName, reasoningDisplay, reasoningEffort}
    property alias idField: idF
    property string invalidField: ""

    spacing: 8
    Layout.fillWidth: true

    function _index(options, value) {
        for (let i = 0; i < options.length; i++)
            if (options[i].value === value) return i
        return 0
    }
    function read() {
        return {
            id: idF.text.trim(),
            name: nameF.text.trim(),
            reasoning_display: settings.reasoningDisplayOptions[displayBox.currentIndex].value,
            reasoning_effort: settings.reasoningEffortOptions[effortBox.currentIndex].value
        }
    }
    // True when something differs from the model the form was opened with.
    function dirty() {
        const start = {
            id: root.initial.id || "",
            name: root.initial.displayName || "",
            reasoning_display: settings.reasoningDisplayOptions[_index(settings.reasoningDisplayOptions,
                root.initial.reasoningDisplay || "final")].value,
            reasoning_effort: settings.reasoningEffortOptions[_index(settings.reasoningEffortOptions,
                root.initial.reasoningEffort || "default")].value
        }
        return JSON.stringify(read()) !== JSON.stringify(start)
    }
    function focusField(id) {
        if (id === "st-model-name") nameF.input.forceActiveFocus()
        else if (id === "st-model-display") displayBox.forceActiveFocus()
        else if (id === "st-model-effort") effortBox.forceActiveFocus()
        else idF.input.forceActiveFocus()
    }
    Component.onCompleted: {
        idF.text = root.initial.id || ""
        nameF.text = root.initial.displayName || ""
        displayBox.currentIndex = _index(settings.reasoningDisplayOptions, root.initial.reasoningDisplay || "final")
        effortBox.currentIndex = _index(settings.reasoningEffortOptions, root.initial.reasoningEffort || "default")
    }

    Note { text: I18n.tr("settings.model.idNote") }
    GridLayout {
        Layout.fillWidth: true
        columns: root.width < 460 ? 1 : 2
        columnSpacing: 10
        rowSpacing: 8
        LabeledField {
            id: idF
            objectName: "model-id"
            label: I18n.tr("settings.model.id")
            mono: true
            invalid: root.invalidField === "st-model-id"
            onEdited: root.invalidField = ""
        }
        LabeledField {
            id: nameF
            objectName: "model-name"
            label: I18n.tr("settings.model.name")
            invalid: root.invalidField === "st-model-name"
            onEdited: root.invalidField = ""
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 4
            FieldLabel { text: I18n.tr("settings.model.display") }
            AppCombo {
                id: displayBox
                objectName: "model-display"
                Layout.fillWidth: true
                Accessible.name: I18n.tr("settings.model.display")
                model: settings.reasoningDisplayOptions.map(option => I18n.tr(option.labelKey))
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 4
            FieldLabel { text: I18n.tr("settings.model.effort") }
            AppCombo {
                id: effortBox
                objectName: "model-effort"
                Layout.fillWidth: true
                Accessible.name: I18n.tr("settings.model.effort")
                model: settings.reasoningEffortOptions.map(option => I18n.tr(option.labelKey))
            }
        }
    }
    Note { text: I18n.tr("settings.model.effortNote") }
}
