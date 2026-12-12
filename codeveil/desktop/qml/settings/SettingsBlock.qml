import QtQuick
import QtQuick.Layouts
import "../theme"

// A framed block inside a settings card (Connection, API key, Models), with
// an optional title. `framed: false` drops the frame and the padding, so
// the same content can also sit directly in the card.
Rectangle {
    id: root
    property string title: ""
    property bool framed: true
    default property alias content: inner.data
    readonly property int pad: framed ? 12 : 0

    Layout.fillWidth: true
    implicitHeight: inner.implicitHeight + pad * 2
    radius: 8
    color: framed ? Theme.bg : "transparent"
    border.width: framed ? 1 : 0
    border.color: Theme.border

    ColumnLayout {
        id: inner
        x: root.pad
        y: root.pad
        width: root.width - root.pad * 2
        spacing: 10

        SectionTitle {
            visible: root.framed && root.title !== ""
            text: root.title
        }
    }
}
