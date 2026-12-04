import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// When chats are archived and deleted, and the automatic title.
SettingsPage {
    id: page
    title: I18n.tr("settings.chats.title")

    GridLayout {
        Layout.fillWidth: true
        columns: page.width < 520 ? 1 : 2
        columnSpacing: 16
        rowSpacing: 10
        NumberField {
            id: archive
            fieldId: "st-archive"
            label: I18n.tr("settings.chats.archiveAfter")
            value: settings.archiveDays
        }
        NumberField {
            id: remove
            fieldId: "st-delete"
            label: I18n.tr("settings.chats.deleteAfter")
            value: settings.deleteDays
        }
    }
    Note {
        text: I18n.tr("settings.chats.daysNote", settings.daysNoteParams(archive.text, remove.text))
    }

    SectionTitle { Layout.topMargin: 8; text: I18n.tr("settings.chats.namesTitle") }
    RowLayout {
        Layout.fillWidth: true
        spacing: 12
        AppSwitch {
            id: autoTitle
            objectName: "st-autotitle"
            Accessible.name: I18n.tr("settings.chats.autoTitle")
            function sync() { checked = settings.autoTitle }
            Component.onCompleted: sync()
            onToggled: settings.autosaveBool("st-autotitle", checked)
            Connections {
                target: settings
                function onStateChanged() { autoTitle.sync() }
            }
        }
        Text {
            Layout.fillWidth: true
            text: I18n.tr("settings.chats.autoTitle")
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            color: Theme.text
            TapHandler {
                onTapped: {
                    autoTitle.toggle()
                    settings.autosaveBool("st-autotitle", autoTitle.checked)
                }
            }
        }
        FieldIndicator { fieldId: "st-autotitle" }
    }
    Note { text: I18n.tr("settings.chats.autoTitleNote") }

    InstructionsSection {}
}
