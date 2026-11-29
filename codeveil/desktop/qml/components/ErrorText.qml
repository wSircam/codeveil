import QtQuick
import "../theme"

// Text for an error object {code, message, params, status}: the provider
// message stays verbatim after a translated label; any other code uses
// errors.<code> or the server's English message. `wrapKey` (optional) wraps
// the message in a translation with an {error} placeholder.
Text {
    id: root
    property var error: null
    property string wrapKey: ""

    function message(err) {
        if (!err) return ""
        if (typeof err === "string") return err
        if (err.code === "provider_error") {
            const label = (err.status === undefined || err.status === null)
                ? I18n.tr("error.providerNoStatus") : I18n.tr("error.provider", { status: err.status })
            return label + " " + (err.message || "")
        }
        const key = "errors." + err.code
        if (err.code) {
            const text = I18n.tr(key, err.params || {})
            if (text !== key && !/\{[A-Za-z0-9_]+\}/.test(text)) return text
        }
        return err.message || I18n.tr("error.unknown")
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
