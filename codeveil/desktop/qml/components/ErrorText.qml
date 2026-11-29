import QtQuick
import "../theme"

// Text for an error object {code, message, params, status}, or a display
// message {key, params, verbatim} already built by a bridge. The rules live
// in codeveil.ui_logic.errors (through settings.errorDisplay): the provider
// message stays verbatim after a translated label; any other code uses
// errors.<code> with its details translated, or the server's English
// message. `wrapKey` (optional) wraps the message in a translation with an
// {error} placeholder.
Text {
    id: root
    property var error: null
    property string wrapKey: ""

    function message(err) {
        if (!err) return ""
        if (typeof err === "string") return err
        if (Msg.isMsg(err)) return Msg.tr(err)
        if (typeof settings === "undefined" || !settings)
            return err.message || I18n.tr("error.unknown")
        return Msg.tr(settings.errorDisplay(err))
    }

    visible: text !== ""
    text: {
        const base = message(error)
        if (base === "") return ""
        return wrapKey === "" ? base : I18n.tr(wrapKey, { error: base })
    }
    wrapMode: Text.Wrap
    font.family: Theme.sans
    font.pixelSize: Theme.fontBody
    color: Theme.error
}
