import QtQuick
import QtQuick.Layouts
import "../theme"

// A details-like block: a clickable header and content that shows when open.
ColumnLayout {
    id: root
    property string title: ""
    property string meta: ""
    property bool mono: false
    property bool open: false
    default property alias content: body.data

    spacing: 4

    Item {
        Layout.fillWidth: true
        implicitHeight: headerRow.implicitHeight + 6
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: root.title
        Keys.onSpacePressed: root.open = !root.open
        Keys.onReturnPressed: root.open = !root.open
        Keys.onEnterPressed: root.open = !root.open

        Rectangle {
            anchors.fill: parent
            anchors.rightMargin: parent.width - headerRow.width - 4
            anchors.leftMargin: -2
            radius: Theme.radius
            color: "transparent"
            border.width: 2
            border.color: Theme.focusRing
            visible: parent.activeFocus
        }
        Row {
            id: headerRow
            anchors.verticalCenter: parent.verticalCenter
            spacing: 6
            Text {
                text: root.open ? "\u25BE" : "\u25B8"
                color: Theme.subtle
                font.pixelSize: Theme.fontBody
            }
            Text {
                text: root.title
                font.family: root.mono ? Theme.mono : Theme.sans
                font.pixelSize: Theme.fontBody
                font.weight: Font.Medium
                color: Theme.text
            }
            Text {
                visible: root.meta !== ""
                text: root.meta
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                color: Theme.subtle
            }
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: root.open = !root.open
        }
    }

    ColumnLayout {
        id: body
        visible: root.open
        Layout.fillWidth: true
        Layout.leftMargin: 14
        spacing: 2
    }
}
