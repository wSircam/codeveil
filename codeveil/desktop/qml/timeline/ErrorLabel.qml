import QtQuick
import "../theme"

// Text of an error view from the timeline bridge ({key, params, fallback, verbatim}).
// A provider error keeps its message verbatim after the translated label; any
// other code uses errors.<code>, or the service's English message when the
// dictionary has no entry for it. `prefixKey` wraps it ("timeline.notSent").
Text {
    id: root
    property var error: ({})
    property string prefixKey: ""

    function describe(e) {
        if (!e || !e.key)
            return ""
        const label = I18n.tr(e.key, e.params || {})
        if (e.verbatim)
            return label + " " + e.verbatim
        if (label === e.key || /\{[A-Za-z0-9_]+\}/.test(label))
            return e.fallback || I18n.tr("error.unknown")
        return label
    }

    readonly property string reason: describe(error)

    text: prefixKey ? I18n.tr(prefixKey, { reason: reason }) : reason
    visible: reason !== ""
    wrapMode: Text.Wrap
    textFormat: Text.PlainText
    font.family: Theme.sans
    font.pixelSize: Theme.fontSmall
    color: Theme.error
}
