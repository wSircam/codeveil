import QtQuick
import QtQuick.Controls
import "../theme"

// Fully styled combo box. `compact` gives the borderless toolbar look.
ComboBox {
    id: root
    property bool compact: false

    implicitHeight: compact ? 28 : 32
    implicitWidth: 160
    hoverEnabled: true
    leftPadding: compact ? 8 : 10
    rightPadding: 26

    background: Rectangle {
        radius: Theme.radius
        color: root.compact ? (root.hovered || root.popup.visible ? Theme.sunken : "transparent") : Theme.panel
        border.width: root.compact ? 0 : 1
        border.color: root.activeFocus ? Theme.accent : Theme.border
    }
    contentItem: Text {
        text: root.displayText
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
        font.family: Theme.sans
        font.pixelSize: root.compact ? Theme.fontSmall : Theme.fontBody
        color: root.compact ? Theme.subtle : Theme.text
    }
    indicator: Icon {
        x: root.width - width - 8
        y: (root.height - height) / 2
        name: "chevronDown"
        size: 12
        color: Theme.subtle
    }
    delegate: ItemDelegate {
        id: item
        required property var modelData
        required property int index
        width: ListView.view ? ListView.view.width : root.width
        height: 30
        hoverEnabled: true
        padding: 0
        leftPadding: 10
        background: Rectangle {
            radius: 4
            color: item.hovered || item.highlighted ? Theme.sunken : "transparent"
        }
        contentItem: Text {
            text: item.modelData
            verticalAlignment: Text.AlignVCenter
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            color: item.index === root.currentIndex ? Theme.accent : Theme.text
            elide: Text.ElideRight
        }
    }
    popup: Popup {
        y: root.compact ? -height - 4 : root.height + 2
        width: Math.max(root.width, 150)
        padding: 4
        implicitHeight: Math.min(contentItem.implicitHeight + 8, 260)
        enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 100 } }
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: root.popup.visible ? root.delegateModel : null
            currentIndex: root.highlightedIndex
            ScrollBar.vertical: AppScrollBar {}
        }
        background: Rectangle {
            radius: 8
            color: Theme.panel
            border.color: Theme.border
        }
    }
}
