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
    ScrollBar.vertical: AppScrollBar {}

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
