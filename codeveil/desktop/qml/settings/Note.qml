import QtQuick
import QtQuick.Layouts
import "../theme"

// Wrapped helper text under a field.
Text {
    Layout.fillWidth: true
    wrapMode: Text.Wrap
    font.family: Theme.sans
    font.pixelSize: Theme.fontSmall
    color: Theme.subtle
    linkColor: Theme.accent
}
