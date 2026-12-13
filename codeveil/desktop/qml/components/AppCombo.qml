import QtQuick
import QtQuick.Controls
import "../theme"

// Fully styled combo box. `compact` gives the borderless toolbar look.
// `dividers`: indices of items drawn with a divider line above them (groups;
// the divider itself is not an item, so it can never be selected).
// `placeholder`: text shown while no item is selected (currentIndex -1).
ComboBox {
    id: root
    property bool compact: false
    // Compact with a rounded outline (composer toolbar).
    property bool pill: false
    property var dividers: []
    property string placeholder: ""
    readonly property bool showsPlaceholder: root.currentIndex < 0 && root.placeholder !== ""

    implicitHeight: pill ? 34 : (compact ? 28 : 32)
    // A disabled combo (e.g. a language locked by the file extension) looks it.
    opacity: enabled ? 1 : 0.55
    implicitWidth: 160
    hoverEnabled: true
    leftPadding: pill ? 12 : (compact ? 8 : 10)
    rightPadding: 26

    // Widest item text (px), so the popup can grow to show full names.
    TextMetrics {
        id: metrics
        font.family: Theme.sans
        font.pixelSize: Theme.fontBody
    }
    readonly property int maxPopupWidth: 480
    // Width the closed combo needs to show the longest of `texts` in full
    // (its own font, paddings and chevron): for combos sized to content.
    FontMetrics {
        id: fitMetrics
        font.family: Theme.sans
        font.pixelSize: root.compact ? Theme.fontSmall : Theme.fontBody
    }
    function fitFor(texts) {
        let widest = 0
        for (const text of texts || []) {
            widest = Math.max(widest, fitMetrics.advanceWidth(String(text)))
        }
        return Math.ceil(widest) + root.leftPadding + root.rightPadding + 4
    }
    function widestItem() {
        let widest = 0
        for (let i = 0; i < root.count; i++) {
            metrics.text = root.textAt(i)
            widest = Math.max(widest, metrics.advanceWidth)
        }
        return Math.ceil(widest)
    }

    background: Rectangle {
        radius: root.pill ? height / 2 : Theme.radius
        color: root.compact ? (root.hovered || (root.popup?.visible ?? false) ? Theme.sunken : "transparent") : Theme.panel
        border.width: root.compact && !root.pill ? 0 : 1
        border.color: root.activeFocus ? Theme.accent : Theme.borderStrong
    }
    contentItem: Text {
        text: root.showsPlaceholder ? root.placeholder : root.displayText
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
        font.family: Theme.sans
        font.pixelSize: root.compact ? Theme.fontSmall : Theme.fontBody
        color: root.compact || root.showsPlaceholder ? Theme.subtle : Theme.text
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
        readonly property bool dividerAbove: (root.dividers || []).indexOf(item.index) >= 0
        readonly property int dividerSpace: item.dividerAbove ? 9 : 0
        width: ListView.view ? ListView.view.width : root.width
        height: 30 + item.dividerSpace
        topPadding: item.dividerSpace
        hoverEnabled: true
        ToolTip.visible: hovered && itemText.truncated
        ToolTip.text: item.modelData
        ToolTip.delay: 400
        padding: 0
        leftPadding: 10
        background: Item {
            Rectangle {
                visible: item.dividerAbove
                x: 4
                y: 4
                width: parent.width - 8
                height: 1
                color: Theme.border
            }
            Rectangle {
                y: item.dividerSpace
                width: parent.width
                height: parent.height - item.dividerSpace
                radius: 4
                color: item.hovered || item.highlighted ? Theme.sunken : "transparent"
            }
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
        enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; easing.type: Theme.ease; duration: 100 } }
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
