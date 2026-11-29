import QtQuick
import QtQuick.Layouts
import "../theme"

// Collapsible section with an animated body.
Item {
    id: root
    property string title: ""
    property bool open: true
    property bool mono: false
    // Non-empty: the open state is remembered for the session (chats.uiFlag).
    property string stateKey: ""
    default property alias content: body.data

    Component.onCompleted: {
        if (stateKey !== "") open = chats.uiFlag(stateKey, open)
    }
    onOpenChanged: {
        if (stateKey !== "") chats.setUiFlag(stateKey, open)
    }

    implicitHeight: header.height + wrap.height
    implicitWidth: 200

    Item {
        id: header
        width: parent.width
        height: 28
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: root.title
        Accessible.checkable: true
        Accessible.checked: root.open
        Accessible.onPressAction: root.open = !root.open
        Keys.onSpacePressed: root.open = !root.open
        Keys.onReturnPressed: root.open = !root.open
        Keys.onEnterPressed: root.open = !root.open

        Rectangle {
            anchors.fill: parent
            anchors.rightMargin: parent.width - row.width - 4
            anchors.leftMargin: -2
            radius: Theme.radius
            color: "transparent"
            border.width: 2
            border.color: Theme.focusRing
            visible: header.activeFocus
        }
        Row {
            id: row
            anchors.verticalCenter: parent.verticalCenter
            spacing: 6
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                name: "chevronRight"
                size: 12
                color: Theme.subtle
                rotation: root.open ? 90 : 0
                Behavior on rotation { NumberAnimation { duration: Theme.animMs; easing.type: Easing.OutCubic } }
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: root.title
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                font.weight: Font.Medium
                color: Theme.subtle
            }
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: root.open = !root.open
        }
    }

    Item {
        id: wrap
        y: header.height
        width: parent.width
        height: root.open ? body.implicitHeight : 0
        clip: true
        Behavior on height { NumberAnimation { duration: Theme.animMs; easing.type: Easing.OutCubic } }
        ColumnLayout {
            id: body
            width: parent.width
            spacing: 4
        }
    }
}
