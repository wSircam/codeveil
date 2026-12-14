import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Read-only list of every library codeveil knows (settings.libraryCatalog,
// from data/libs): what turns each one on and the versions its names were
// checked against. Turning a library on or off for a chat is done in the
// Files tab of the Context panel.
SettingsPage {
    id: page
    title: I18n.tr("settings.libraries.title")

    readonly property var catalog: settings.libraryCatalog || []
    readonly property var ecosystems: ["jvm", "swift"]

    Note { text: I18n.tr("settings.libraries.intro") }

    Repeater {
        model: page.ecosystems
        delegate: ColumnLayout {
            id: group
            required property string modelData
            readonly property var items: page.catalog.filter(item => item.ecosystem === group.modelData)
            Layout.fillWidth: true
            spacing: 6
            visible: items.length > 0

            SectionTitle {
                Layout.topMargin: 6
                text: I18n.tr("settings.libraries.ecosystem." + group.modelData,
                              { count: group.items.length })
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }

            Repeater {
                model: group.items
                delegate: Rectangle {
                    id: card
                    required property var modelData
                    readonly property string tested: card.modelData.verified.length === 0
                        ? I18n.tr("settings.libraries.notTested")
                        : card.modelData.verified.map(version => card.modelData.ecosystem === "swift"
                              ? I18n.tr("settings.libraries.xcode", { version: version })
                              : version).join(", ")
                    objectName: "library-" + card.modelData.id
                    Layout.fillWidth: true
                    implicitHeight: body.implicitHeight + 16
                    radius: Theme.radius
                    color: Theme.raised
                    border.color: Theme.border
                    Accessible.role: Accessible.StaticText
                    Accessible.name: card.modelData.name + ". "
                                     + I18n.tr("settings.libraries.testedWith", { versions: card.tested })

                    ColumnLayout {
                        id: body
                        x: 10
                        y: 8
                        width: card.width - 20
                        spacing: 2
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Text {
                                Layout.fillWidth: true
                                text: card.modelData.name
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                font.family: Theme.sans
                                font.pixelSize: Theme.fontBody
                                font.weight: Font.Medium
                                color: Theme.text
                            }
                            Text {
                                text: I18n.tr("settings.libraries.names", { count: card.modelData.names })
                                font.family: Theme.sans
                                font.pixelSize: 11
                                color: Theme.subtle
                            }
                        }
                        Text {
                            Layout.fillWidth: true
                            text: I18n.tr("settings.libraries.usedFrom", {
                                languages: card.modelData.languages.map(id => id === "xml"
                                    ? I18n.tr("settings.libraries.androidXml")
                                    : I18n.tr("language." + id)).join(", ") })
                            wrapMode: Text.Wrap
                            font.family: Theme.sans
                            font.pixelSize: Theme.fontSmall
                            color: Theme.text
                        }
                        Text {
                            Layout.fillWidth: true
                            text: card.modelData.triggers.map(t => t.endsWith(".") ? t + "*" : t).join("  ")
                            textFormat: Text.PlainText
                            wrapMode: Text.WrapAnywhere
                            font.family: Theme.mono
                            font.pixelSize: Theme.fontSmall
                            color: Theme.subtle
                        }
                        Text {
                            Layout.fillWidth: true
                            text: I18n.tr("settings.libraries.testedWith", { versions: card.tested })
                            wrapMode: Text.Wrap
                            font.family: Theme.sans
                            font.pixelSize: Theme.fontSmall
                            color: Theme.text
                        }
                    }
                }
            }
        }
    }
}
