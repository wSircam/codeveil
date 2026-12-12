import QtQuick
import QtQuick.Layouts
import "../theme"

Rectangle {
    id: root
    default property alias content: column.data
    property int padding: 14

    color: Theme.raised
    border.color: Theme.border
    radius: 8
    implicitHeight: column.implicitHeight + padding * 2

    ColumnLayout {
        id: column
        x: root.padding
        y: root.padding
        width: root.width - root.padding * 2
        spacing: 8
    }
}
