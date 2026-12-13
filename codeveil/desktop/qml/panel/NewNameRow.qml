import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// A pending NEW_ name of the Names tab: its kind (class, function or
// property, when known), the other places where it appears, and the
// real-name field with Save and Ignore.
ColumnLayout {
    id: root
    property string name: ""
    // "class", "function", "property" or "" (unknown).
    property string kind: ""
    // Other places where the name appears (place maps of the bridge).
    property var also: []
    property var error: null
    property bool busy: false
    // Read only (a fork draft shows the names of the chat it comes from).
    property bool locked: false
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

    RowLayout {
        Layout.fillWidth: true
        spacing: 6
        KindBadge { kind: root.kind; visible: root.kind !== "" }
        Text {
            Layout.fillWidth: true
            text: root.name
            elide: Text.ElideRight
            font.family: Theme.mono
            font.pixelSize: Theme.fontSmall
            color: Theme.text
        }
    }
    Text {
        Layout.fillWidth: true
        visible: root.also.length > 0
        text: I18n.tr("names.alsoIn", { places: root.also.map(placeText).join(", ") })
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
            enabled: !root.busy && !root.locked
            text: root.draft
            onTextChanged: if (text !== root.draft) root.draftEdited(text)
            onAccepted: root.save()
        }
        AccentButton {
            implicitHeight: 28
            text: I18n.tr("common.save")
            enabled: !root.busy && !root.locked
            onClicked: root.save()
        }
        IconButton {
            iconName: "close"
            implicitWidth: 28
            implicitHeight: 28
            iconSize: 14
            tip: I18n.tr("context.ignoreTitle")
            enabled: !root.busy && !root.locked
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
