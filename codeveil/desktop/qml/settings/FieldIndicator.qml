import QtQuick
import "../theme"
import "../components"

// Autosave indicator next to a loose field: saving, saved (fades out),
// error (stays until the field is edited) or nothing.
Text {
    id: root
    property string fieldId: ""
    property string kind: ""       // "", "saving", "ok" or "error"
    property var message: ({})     // the error message or object when kind is "error"
    readonly property bool invalid: kind === "error"

    function reset() {
        fade.stop()
        opacity = 1
        kind = ""
    }

    visible: kind !== ""
    leftPadding: kind === "saving" ? spinner.width + 6 : 0
    text: kind === "saving" ? I18n.tr("settings.saving")
          : (kind === "ok" ? I18n.tr("settings.saved") : (kind === "error" ? SettingsText.text(message) : ""))
    wrapMode: Text.Wrap
    font.family: Theme.sans
    font.pixelSize: Theme.fontSmall
    font.weight: kind === "error" ? Font.DemiBold : Font.Normal
    color: kind === "error" ? Theme.error : Theme.subtle
    Accessible.role: Accessible.StaticText
    Accessible.name: text

    Spinner {
        id: spinner
        y: (root.height - height) / 2
        size: 12
        running: root.kind === "saving"
    }

    Connections {
        target: settings
        function onFieldStatus(id, kind, message) {
            if (id !== root.fieldId) return
            fade.stop()
            root.opacity = 1
            root.kind = kind === "clear" ? "" : kind
            root.message = message
            if (kind === "ok") fade.restart()
        }
    }
    SequentialAnimation {
        id: fade
        PauseAnimation { duration: 1600 }
        NumberAnimation { target: root; property: "opacity"; to: 0; easing.type: Theme.ease; duration: Theme.slowMs }
        ScriptAction { script: { root.kind = ""; root.opacity = 1 } }
    }
}
