import QtQuick
import "../theme"

// Text of an error view from the timeline bridge: a display message
// {key, params, verbatim} built by codeveil.ui_logic.errors (provider errors
// keep their message verbatim after the translated label; error details
// such as field labels are translated). `prefixKey` wraps it
// ("timeline.notSent").
Text {
    id: root
    property var error: ({})
    property string prefixKey: ""

    readonly property string reason: Msg.tr(error)

    text: prefixKey ? I18n.tr(prefixKey, { reason: reason }) : reason
    visible: reason !== ""
    wrapMode: Text.Wrap
    textFormat: Text.PlainText
    font.family: Theme.sans
    font.pixelSize: Theme.fontSmall
    color: Theme.error
}
