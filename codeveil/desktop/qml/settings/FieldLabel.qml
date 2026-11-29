import QtQuick
import QtQuick.Layouts
import "../theme"

// Label above a field.
Text {
    Layout.fillWidth: true
    wrapMode: Text.Wrap
    font.family: Theme.sans
    font.pixelSize: Theme.fontSmall
    font.weight: Font.Medium
    color: Theme.text
}
