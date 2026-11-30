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

    // Widest item text (px), so the popup can grow to show full names.
    TextMetrics {
        id: metrics
        font.family: Theme.sans
        font.pixelSize: Theme.fontBody
    }
    readonly property int maxPopupWidth: 480
    function widestItem() {
        let widest = 0
        for (let i = 0; i < root.count; i++) {
            metrics.text = root.textAt(i)
            widest = Math.max(widest, metrics.advanceWidth)
        }
        return Math.ceil(widest)
    }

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
        ToolTip.visible: hovered && itemText.truncated
        ToolTip.text: item.modelData
        ToolTip.delay: 400
        padding: 0
        leftPadding: 10
        background: Rectangle {
            radius: 4
            color: item.hovered || item.highlighted ? Theme.sunken : "transparent"
        }
        contentItem: Text {
            id: itemText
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
        // Fit the widest item (plus delegate/list padding), within the combo
        // width and a cap (480 px or the window width minus margins).
        // Computed on open to avoid binding loops with the model.
        width: Math.max(root.width, 150)
        onAboutToShow: {
            const win = root.Window.window ? root.Window.window.width : root.maxPopupWidth
            const cap = Math.min(root.maxPopupWidth, win - 24)
            width = Math.max(root.width, 150, Math.min(root.widestItem() + 30, cap))
        }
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
