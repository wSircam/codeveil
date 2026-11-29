import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// The saved key of a provider that no longer exists, with a two-step delete.
ColumnLayout {
    id: root
    property string keyName: ""
    property string tag: ""
    property bool confirming: false
    property bool deleted: false

    Layout.fillWidth: true
    spacing: 4

    function reset() {
        confirming = false
        timer.stop()
    }

    Connections {
        target: SettingsUi
        function onClearKeys() { root.reset() }
    }
    Connections {
        target: settings
        function onDone(tag, result) {
            if (tag !== root.tag) return
            root.tag = ""
            if (result.ok) {
                root.deleted = true
                message.notify(I18n.tr("settings.key.deleted"), "")
            } else {
                message.notify(SettingsText.text(result.message), "error")
            }
        }
    }
    Timer {
        id: timer
        interval: 5000
        onTriggered: { root.reset(); message.clear() }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 10
        Text {
            Layout.fillWidth: true
            text: "api_key_" + root.keyName + ".txt"
            elide: Text.ElideMiddle
            font.family: Theme.mono
            font.pixelSize: Theme.fontBody
            color: Theme.text
        }
        AccentButton {
            outlined: true
            enabled: !root.deleted && root.tag === ""
            text: root.confirming ? I18n.tr("settings.key.confirmDelete") : I18n.tr("common.delete")
            Accessible.name: I18n.tr("settings.orphans.deleteLabel", { name: root.keyName })
            onClicked: {
                if (!root.confirming) {
                    root.confirming = true
                    message.notify(I18n.tr("settings.key.confirmDeleteNote"), "")
                    timer.restart()
                    return
                }
                root.reset()
                root.tag = SettingsText.newTag("orphan")
                settings.deleteKey(root.tag, root.keyName)
            }
        }
    }
    CardMessage { id: message }
}
