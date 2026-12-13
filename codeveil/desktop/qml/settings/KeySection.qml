import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// API key of a saved provider (write only: the key is never shown or read
// back) and the connection test.
ColumnLayout {
    id: root
    property string providerName: ""
    property string keyStatus: "not_configured"
    property string keyStorage: ""
    property var models: []

    readonly property string status: ["saved", "unreadable", "target_changed"].indexOf(keyStatus) >= 0
                                     ? keyStatus : "not_configured"
    readonly property string storage: root.status !== "not_configured"
                                      && (keyStorage === "keyring" || keyStorage === "file") ? keyStorage : ""
    property string saveTag: ""
    property string deleteTag: ""
    property string testTag: ""
    property string targetTag: ""
    property bool confirmingDelete: false

    function focusKey() { keyF.input.forceActiveFocus(); return keyF.input }
    function resetDelete() {
        confirmingDelete = false
        deleteTimer.stop()
        message.clear()
    }

    Layout.fillWidth: true
    spacing: 8

    Connections {
        target: SettingsUi
        function onClearKeys() {
            keyF.text = ""
            root.resetDelete()
        }
    }
    Connections {
        target: settings
        function onDone(tag, result) {
            if (tag === root.saveTag) {
                root.saveTag = ""
                if (result.ok) {
                    keyF.text = ""
                    message.notify(I18n.tr("settings.key.saved"), "")
                } else {
                    message.notify(SettingsText.text(result.message), "error")
                }
            } else if (tag === root.deleteTag) {
                root.deleteTag = ""
                if (result.ok) message.notify(I18n.tr("settings.key.deleted"), "")
                else message.notify(SettingsText.text(result.message), "error")
            } else if (tag === root.targetTag) {
                root.targetTag = ""
                if (result.ok) {
                    message.notify(I18n.tr(result.key.status === "not_configured"
                                           ? "settings.key.deleted" : "settings.key.saved"), "")
                } else {
                    message.notify(SettingsText.text(result.message), "error")
                }
            } else if (tag === root.testTag) {
                root.testTag = ""
                testButton.enabled = true
                if (result.ok) {
                    testResult.notify(I18n.tr("settings.test.ok",
                        { provider: result.provider, model: result.model }), "ok")
                } else {
                    testResult.notify(SettingsText.text(result.message), "error")
                }
            }
        }
    }
    Timer {
        id: deleteTimer
        interval: 5000
        onTriggered: root.resetDelete()
    }

    SectionTitle { text: I18n.tr("settings.key.title") }
    Note {
        text: I18n.tr("settings.key.status", { status: I18n.tr("settings.key.status." + root.status) })
        Accessible.role: Accessible.StaticText
    }
    Note {
        objectName: "key-storage"
        visible: root.storage !== ""
        text: root.storage === "" ? "" : I18n.tr("settings.key.storage." + root.storage)
        Accessible.role: Accessible.StaticText
    }
    Note {
        objectName: "key-unreadable"
        visible: root.status === "unreadable"
        text: I18n.tr("settings.key.unreadableNote")
        Accessible.role: Accessible.StaticText
    }
    Note {
        objectName: "key-target-changed"
        visible: root.status === "target_changed"
        text: I18n.tr("settings.key.targetChangedNote")
        Accessible.role: Accessible.StaticText
    }
    RowLayout {
        visible: root.status === "target_changed"
        spacing: 8
        AccentButton {
            objectName: "key-keep"
            text: I18n.tr("settings.key.keep")
            enabled: root.targetTag === ""
            onClicked: {
                root.targetTag = SettingsText.newTag("key")
                settings.confirmKeyTarget(root.targetTag, root.providerName, "keep")
            }
        }
        AccentButton {
            objectName: "key-clear"
            outlined: true
            text: I18n.tr("settings.key.clear")
            enabled: root.targetTag === ""
            onClicked: {
                root.targetTag = SettingsText.newTag("key")
                settings.confirmKeyTarget(root.targetTag, root.providerName, "clear")
            }
        }
        Item { Layout.fillWidth: true }
    }
    LabeledField {
        id: keyF
        objectName: "key-field"
        label: I18n.tr("settings.key.paste")
        mono: true
        echoMode: TextInput.Password
        placeholderText: {
            const key = settings.keyPlaceholderKey(root.status)
            return key === "" ? "" : I18n.tr(key)
        }
        Component.onCompleted: input.inputMethodHints =
            Qt.ImhSensitiveData | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
        onAccepted: saveButton.clicked()
    }
    RowLayout {
        spacing: 8
        AccentButton {
            id: saveButton
            objectName: "key-save"
            text: I18n.tr("settings.key.save")
            enabled: root.saveTag === ""
            onClicked: {
                const key = keyF.text.trim()
                if (key === "") {
                    message.notify(I18n.tr("settings.key.pasteFirst"), "error")
                    return
                }
                root.saveTag = SettingsText.newTag("key")
                settings.saveKey(root.saveTag, root.providerName, key)
            }
        }
        AccentButton {
            id: deleteButton
            objectName: "key-delete"
            outlined: true
            text: root.confirmingDelete ? I18n.tr("settings.key.confirmDelete") : I18n.tr("settings.key.delete")
            enabled: root.status !== "not_configured" && root.deleteTag === ""
            onClicked: {
                if (!root.confirmingDelete) {
                    root.confirmingDelete = true
                    message.notify(I18n.tr("settings.key.confirmDeleteNote"), "")
                    deleteTimer.restart()
                    return
                }
                root.resetDelete()
                root.deleteTag = SettingsText.newTag("key")
                settings.deleteKey(root.deleteTag, root.providerName)
            }
        }
        Item { Layout.fillWidth: true }
    }
    CardMessage { id: message; objectName: "key-message" }

    RowLayout {
        Layout.fillWidth: true
        Layout.topMargin: 4
        spacing: 10
        ColumnLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignBottom
            spacing: 4
            FieldLabel { text: I18n.tr("settings.test.model") }
            AppCombo {
                id: testModel
                Layout.fillWidth: true
                Accessible.name: I18n.tr("settings.test.model")
                model: root.models.map(item => item.name || item.id)
            }
        }
        AccentButton {
            id: testButton
            objectName: "key-test"
            Layout.alignment: Qt.AlignBottom
            outlined: true
            text: I18n.tr("settings.test.button")
            onClicked: {
                const item = root.models[testModel.currentIndex]
                if (!item) return
                enabled = false
                testResult.notify(I18n.tr("settings.test.testing"), "busy")
                root.testTag = SettingsText.newTag("test")
                settings.testConnection(root.testTag, root.providerName, item.id)
            }
        }
    }
    CardMessage {
        id: testResult
        objectName: "test-result"
        autoClear: false
        reserveSpace: true
    }
}
