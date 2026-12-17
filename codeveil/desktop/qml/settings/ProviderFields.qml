import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Name, type, baseURL (with help that depends on the type), max_tokens,
// timeout and streaming of a provider.
ColumnLayout {
    id: root
    property var info: ({})       // provider data; the fields start from it
    property bool saved: false    // a saved provider (renaming moves its saved key to the new name)
    property string invalidField: ""
    readonly property var types: ["openai", "anthropic"]

    spacing: 8
    Layout.fillWidth: true

    // (Re)fills the fields from `info`.
    function load() {
        nameF.text = info.name || ""
        typeBox.currentIndex = info.type === "anthropic" ? 1 : 0
        urlF.text = info.baseUrl || ""
        maxF.text = info.maxTokens || ""
        timeoutF.text = info.timeout || ""
        streamSwitch.checked = info.stream !== false
        invalidField = ""
    }
    function read() {
        return {
            name: nameF.text.trim(),
            type: types[typeBox.currentIndex],
            baseURL: urlF.text.trim(),
            max_tokens: maxF.text.trim(),
            timeout: timeoutF.text.trim(),
            stream: streamSwitch.checked
        }
    }
    // True when something differs from `info`.
    function dirty() {
        const data = read()
        return data.name !== (info.name || "")
            || data.type !== (info.type === "anthropic" ? "anthropic" : "openai")
            || data.baseURL !== (info.baseUrl || "")
            || data.max_tokens !== (info.maxTokens || "")
            || data.timeout !== (info.timeout || "")
            || data.stream !== (info.stream !== false)
    }
    function focusField(id) {
        if (id === "st-type") typeBox.forceActiveFocus()
        else if (id === "st-url") urlF.input.forceActiveFocus()
        else if (id === "st-max-tokens") maxF.input.forceActiveFocus()
        else if (id === "st-provider-timeout") timeoutF.input.forceActiveFocus()
        else nameF.input.forceActiveFocus()
        if (id) invalidField = id
    }
    Component.onCompleted: load()

    RowLayout {
        Layout.fillWidth: true
        spacing: 10
        LabeledField {
            id: nameF
            objectName: "prov-name"
            label: I18n.tr("settings.provider.name")
            invalid: root.invalidField === "st-name"
            onEdited: root.invalidField = ""
        }
        ColumnLayout {
            Layout.preferredWidth: 150
            Layout.alignment: Qt.AlignTop
            spacing: 4
            FieldLabel { text: I18n.tr("settings.provider.type") }
            AppCombo {
                id: typeBox
                objectName: "prov-type"
                Layout.fillWidth: true
                Accessible.name: I18n.tr("settings.provider.type")
                model: [I18n.tr("settings.provider.typeOpenai"), I18n.tr("settings.provider.typeAnthropic")]
            }
        }
    }
    Note { text: I18n.tr("settings.provider.typeHelp") }
    Note {
        visible: root.saved && root.info.keyStatus !== "not_configured" && nameF.text.trim() !== root.info.name
        text: I18n.tr("settings.provider.renameNote")
    }
    LabeledField {
        id: urlF
        objectName: "prov-url"
        label: I18n.tr("labels.baseurl")
        mono: true
        invalid: root.invalidField === "st-url"
        onEdited: root.invalidField = ""
    }
    // Base URL help: it depends on the type, so it keeps the height of the
    // longer text and the layout does not jump when the type changes.
    Note {
        id: urlHelp
        text: I18n.tr("settings.provider.help." + root.types[typeBox.currentIndex])
              + I18n.tr("settings.provider.httpsHelp")
        Layout.preferredHeight: Math.max(helpOpenai.implicitHeight, helpAnthropic.implicitHeight)
        verticalAlignment: Text.AlignTop
        Note {
            id: helpOpenai
            visible: false
            width: urlHelp.width
            text: I18n.tr("settings.provider.help.openai") + I18n.tr("settings.provider.httpsHelp")
        }
        Note {
            id: helpAnthropic
            visible: false
            width: urlHelp.width
            text: I18n.tr("settings.provider.help.anthropic") + I18n.tr("settings.provider.httpsHelp")
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 10
        LabeledField {
            id: maxF
            objectName: "prov-max"
            label: I18n.tr("settings.provider.maxTokens")
            validator: RegularExpressionValidator { regularExpression: /[0-9]*/ }
            invalid: root.invalidField === "st-max-tokens"
            onEdited: root.invalidField = ""
        }
        LabeledField {
            id: timeoutF
            objectName: "prov-timeout"
            label: I18n.tr("settings.provider.timeout")
            validator: RegularExpressionValidator { regularExpression: /[0-9]*\.?[0-9]*/ }
            invalid: root.invalidField === "st-provider-timeout"
            onEdited: root.invalidField = ""
        }
    }
    RowLayout {
        Layout.fillWidth: true
        Layout.topMargin: 4
        spacing: 12
        AppSwitch {
            id: streamSwitch
            objectName: "prov-stream"
            checked: true
            Accessible.name: I18n.tr("settings.provider.stream")
        }
        Text {
            Layout.fillWidth: true
            text: I18n.tr("settings.provider.stream")
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            color: Theme.text
        }
    }
    Note { text: I18n.tr("settings.provider.streamHelp") }
}
