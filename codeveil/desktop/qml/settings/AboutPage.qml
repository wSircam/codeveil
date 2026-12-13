import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// App name and version, the official repository (opened only on click),
// the license and the privacy promise.
SettingsPage {
    id: page
    title: I18n.tr("settings.about.title")

    Text {
        Layout.fillWidth: true
        text: I18n.tr("desktop.menu.aboutBody", { version: settings.appVersion })
        wrapMode: Text.Wrap
        font.family: Theme.sans
        font.pixelSize: Theme.fontBody
        color: Theme.text
    }
    FieldLabel { text: I18n.tr("settings.about.repository") }
    Text {
        objectName: "about-repository"
        Layout.fillWidth: true
        text: "<a href=\"" + settings.repositoryUrl + "\">" + settings.repositoryUrl + "</a>"
        textFormat: Text.RichText
        wrapMode: Text.WrapAnywhere
        font.family: Theme.sans
        font.pixelSize: Theme.fontBody
        color: Theme.text
        linkColor: Theme.accent
        onLinkActivated: (link) => Qt.openUrlExternally(link)
        HoverHandler { cursorShape: parent.hoveredLink !== "" ? Qt.PointingHandCursor : Qt.ArrowCursor }
        Accessible.role: Accessible.Link
        Accessible.name: settings.repositoryUrl
    }
    FieldLabel { text: I18n.tr("settings.about.license") }
    Text {
        objectName: "about-license"
        Layout.fillWidth: true
        text: settings.licenseName
        font.family: Theme.sans
        font.pixelSize: Theme.fontBody
        color: Theme.text
    }
    FieldLabel { text: I18n.tr("settings.about.privacyTitle") }
    Note { text: I18n.tr("settings.about.privacy") }
}
