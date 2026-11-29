import QtQuick
import "../theme"

// Shows an error map {code, message, params}. The AI provider message is shown
// verbatim; every other error is translated from errors.<code>.
Text {
    id: root
    property var error: null

    visible: text !== ""
    text: !error ? ""
          : (error.code === "provider_error" ? error.message
                                             : I18n.tr("errors." + error.code, error.params))
    wrapMode: Text.WordWrap
    font.family: Theme.sans
    font.pixelSize: Theme.fontSmall
    color: Theme.error
}
