import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Personal sensitive terms (terms.txt) and names that are not obfuscated (user.txt).
SettingsPage {
    id: page
    title: I18n.tr("settings.privacy.title")

    TextListArea {
        fieldId: "st-terms"
        label: I18n.tr("settings.privacy.terms")
        note: I18n.tr("settings.privacy.termsNote")
        value: settings.terms
    }
    TextListArea {
        Layout.topMargin: 8
        fieldId: "st-user"
        label: I18n.tr("settings.privacy.user")
        note: I18n.tr("settings.privacy.userNote")
        value: settings.user
    }
}
