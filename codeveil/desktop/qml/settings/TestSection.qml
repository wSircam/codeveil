import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Connection test of a saved provider: pick one of its models and send a
// short request. It sits last in the card, after the key and the models.
ColumnLayout {
    id: root
    property string providerName: ""
    property var models: []
    property string testTag: ""

    Layout.fillWidth: true
    spacing: 8

    Connections {
        target: settings
        function onDone(tag, result) {
            if (tag !== root.testTag) return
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

    RowLayout {
        Layout.fillWidth: true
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
