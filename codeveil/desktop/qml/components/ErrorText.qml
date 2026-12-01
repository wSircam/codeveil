import QtQuick
import "../theme"

// Text for an error object {code, message, params, status}, or a display
// message {key, params, verbatim} already built by a bridge. The rules live
// in codeveil.ui_logic.errors (through I18n.errorDisplay): the provider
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
        const display = I18n.errorDisplay(err)
        return display ? Msg.tr(display) : (err.message || I18n.tr("error.unknown"))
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
