import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Review before sending, personal sensitive terms (terms.txt) and names that
// are not obfuscated (user.txt).
SettingsPage {
    id: page
    title: I18n.tr("settings.privacy.title")

    // Same switch as in the Review (one app-wide state).
    ReviewGateRow {
        Layout.fillWidth: true
        Layout.bottomMargin: 12
    }

    TextListArea {
        fieldId: "st-terms"
        label: I18n.tr("settings.privacy.terms")
        note: I18n.tr("settings.privacy.termsNote")
        placeholder: I18n.tr("settings.privacy.termsExample")
        value: settings.terms
    }
    TextListArea {
        Layout.topMargin: 8
        fieldId: "st-user"
        label: I18n.tr("settings.privacy.user")
        note: I18n.tr("settings.privacy.userNote")
        placeholder: I18n.tr("settings.privacy.userExample")
        value: settings.user
    }
}
