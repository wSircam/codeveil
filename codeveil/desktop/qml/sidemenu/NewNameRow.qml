import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// A pending NEW_ name: real-name field, Save and Ignore.
ColumnLayout {
    id: root
    property string name: ""
    property var places: []
    property var error: null
    property bool busy: false
    // Text typed before the row was rebuilt, and the report of what is typed now.
    property string draft: ""
    signal draftEdited(string text)
    spacing: 4

    function placeText(place) {
        return place.key ? I18n.tr(place.key, place.params) : place.text
    }
    function save() {
        const real = field.text.trim()
        if (real === "") {
            requiredNote.visible = true
            field.forceActiveFocus()
            return
        }
        requiredNote.visible = false
        root.error = null
        root.busy = true
        chats.resolveNew(root.name, real)
    }

    Connections {
        target: chats
        function onNewNameFailed(name, err) {
            if (name === root.name && root.busy) { root.busy = false; root.error = err }
        }
    }

    Text {
        Layout.fillWidth: true
        text: root.name
        elide: Text.ElideRight
        font.family: Theme.mono
        font.pixelSize: Theme.fontSmall
        color: Theme.text
    }
    Text {
        Layout.fillWidth: true
        text: root.places.map(placeText).join(", ")
        wrapMode: Text.WordWrap
        font.family: Theme.sans
        font.pixelSize: 11
        color: Theme.subtle
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 4
        AppField {
            id: field
            Layout.fillWidth: true
            implicitHeight: 28
            placeholderText: I18n.tr("context.realNamePlaceholder")
            Accessible.name: root.name + ": " + I18n.tr("context.realNamePlaceholder")
            enabled: !root.busy
            text: root.draft
            onTextChanged: if (text !== root.draft) root.draftEdited(text)
            onAccepted: root.save()
        }
        AccentButton {
            implicitHeight: 28
            text: I18n.tr("common.save")
            enabled: !root.busy
            onClicked: root.save()
        }
        IconButton {
            iconName: "close"
            implicitWidth: 28
            implicitHeight: 28
            iconSize: 14
            tip: I18n.tr("context.ignoreTitle")
            enabled: !root.busy
            onClicked: { root.busy = true; chats.ignoreNew(root.name) }
        }
    }
    Text {
        id: requiredNote
        visible: false
        text: I18n.tr("context.realNameRequired")
        font.family: Theme.sans
        font.pixelSize: 11
        color: Theme.error
    }
    ErrorText { Layout.fillWidth: true; error: root.error }
}
