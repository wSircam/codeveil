import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Theme and language. Both apply at once and last for the session: the
// configuration has no place to store them.
SettingsPage {
    id: page
    title: I18n.tr("settings.appearance.title")

    FieldLabel { text: I18n.tr("settings.appearance.theme") }
    Segmented {
        objectName: "st-theme"
        Layout.alignment: Qt.AlignLeft
        current: appState.theme
        options: [
            { value: "system", label: I18n.tr("settings.appearance.themeAuto") },
            { value: "light", label: I18n.tr("settings.appearance.themeLight") },
            { value: "dark", label: I18n.tr("settings.appearance.themeDark") }
        ]
        onPicked: (value) => appState.setTheme(value)
    }
    Note { text: I18n.tr("desktop.settings.themeNote") }

    FieldLabel {
        Layout.topMargin: 8
        text: I18n.tr("settings.appearance.language")
    }
    Segmented {
        objectName: "st-language"
        Layout.alignment: Qt.AlignLeft
        current: appState.language
        options: settings.languages.map(language => ({ value: language.code, label: language.name }))
        onPicked: (value) => appState.setLanguage(value)
    }
    Note { text: I18n.tr("desktop.settings.languageNote") }
}
