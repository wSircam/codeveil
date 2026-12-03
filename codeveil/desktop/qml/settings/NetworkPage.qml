import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Default model and the global timeout.
SettingsPage {
    id: page
    title: I18n.tr("settings.network.title")

    FieldLabel { text: I18n.tr("settings.network.default") }
    RowLayout {
        Layout.fillWidth: true
        spacing: 10
        AppCombo {
            id: defaultBox
            objectName: "st-default"
            Layout.fillWidth: true
            Layout.maximumWidth: 420
            Accessible.name: I18n.tr("settings.network.default")
            model: [I18n.tr("settings.network.firstInList")].concat(
                settings.defaultChoices.map(choice => choice.label))
            // Shows the saved default (0 is "the first in the list").
            function sync() { currentIndex = settings.defaultIndex + 1 }
            onModelChanged: Qt.callLater(sync)
            Component.onCompleted: sync()
            onActivated: (index) => {
                if (index === 0) {
                    settings.autosaveDefault("", "")
                } else {
                    const choice = settings.defaultChoices[index - 1]
                    settings.autosaveDefault(choice.provider, choice.model)
                }
            }
            Connections {
                target: settings
                function onStateChanged() { defaultBox.sync() }
            }
        }
        FieldIndicator {
            Layout.fillWidth: true
            fieldId: "st-default"
        }
    }
    Note { text: I18n.tr("settings.network.defaultNote") }

    NumberField {
        Layout.topMargin: 8
        fieldId: "st-timeout"
        label: I18n.tr("settings.network.timeout")
        value: settings.timeout
    }
    Note { text: I18n.tr("settings.network.timeoutNote") }
}
