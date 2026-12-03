import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// "Save / Cancel" row of an open card or model row.
RowLayout {
    id: root
    property string what: ""
    property bool busy: false
    property string ident: ""   // prefix of the object names (provider, model)
    signal save()
    signal cancel()

    spacing: 8
    AccentButton {
        objectName: root.ident + "save-button"
        text: I18n.tr("common.save")
        enabled: !root.busy
        Accessible.name: I18n.tr("settings.saveLabel", { what: root.what })
        onClicked: root.save()
    }
    AccentButton {
        objectName: root.ident + "cancel-button"
        outlined: true
        text: I18n.tr("common.cancel")
        enabled: !root.busy
        Accessible.name: I18n.tr("settings.cancelLabel", { what: root.what })
        onClicked: root.cancel()
    }
    Item { Layout.fillWidth: true }
}
