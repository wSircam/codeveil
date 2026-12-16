import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// One page of the settings dialog: a title and scrolling content.
ScrollView {
    id: root
    property string title: ""
    default property alias content: column.data

    clip: true
    contentWidth: availableWidth
    contentHeight: column.implicitHeight + 44
    ScrollBar.vertical: AppScrollBar { view: root }

    // Scrolls the page so `item` is fully shown (or its top, when it is taller).
    // Waits a tick: a card that just opened has not been laid out yet.
    function ensureVisible(item) {
        Qt.callLater(function () {
            const flick = root.contentItem
            if (!item || !flick || !flick.contentItem) return
            const top = item.mapToItem(flick.contentItem, 0, 0).y
            const bottom = top + item.height
            const margin = 12
            let y = flick.contentY
            if (bottom + margin > y + flick.height) y = bottom + margin - flick.height
            if (top - margin < y) y = top - margin
            flick.contentY = Math.max(0, Math.min(y, Math.max(0, flick.contentHeight - flick.height)))
        })
    }

    ColumnLayout {
        id: column
        x: 22
        y: 20
        width: root.availableWidth - 44
        spacing: 12

        Text {
            Layout.fillWidth: true
            text: root.title
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: 16
            font.weight: Font.DemiBold
            color: Theme.text
            Accessible.role: Accessible.Heading
        }
    }
}
