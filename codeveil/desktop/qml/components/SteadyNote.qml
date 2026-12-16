import QtQuick
import "../theme"

// A small grey note under a view switch that keeps one height for every
// view: as tall as the tallest of `notes` at this width, so switching views
// (a one-line note to a two-line one) does not move what is below it.
Item {
    id: root
    property string text: ""
    // Every text this note can show.
    property var notes: []
    implicitHeight: Math.max(shown.implicitHeight, measure.tallest)

    Text {
        id: shown
        width: root.width
        text: root.text
        wrapMode: Text.WordWrap
        font.family: Theme.sans
        font.pixelSize: Theme.fontSmall
        color: Theme.subtle
    }

    Item {
        id: measure
        property real tallest: 0
        visible: false
        function update() {
            let tallest = 0
            for (let i = 0; i < probes.count; i++) {
                const probe = probes.itemAt(i)
                if (probe) tallest = Math.max(tallest, probe.implicitHeight)
            }
            measure.tallest = tallest
        }
        Repeater {
            id: probes
            model: root.notes
            Text {
                required property string modelData
                width: root.width
                text: modelData
                wrapMode: Text.WordWrap
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                onImplicitHeightChanged: Qt.callLater(measure.update)
                Component.onCompleted: Qt.callLater(measure.update)
            }
        }
    }
}
