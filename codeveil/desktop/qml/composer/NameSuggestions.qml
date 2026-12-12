import QtQuick
import QtQuick.Controls
import "../theme"
import "../components"

// Code name suggestions shown above the caret of the message field. It
// never takes the focus: the field keeps typing and handles the keys
// (arrows, Tab or Enter, Esc); a click inserts a name too.
Popup {
    id: root
    property Item target: null
    property var items: []
    property int current: 0
    property bool shown: false
    signal picked(int index)

    parent: target
    visible: shown && items.length > 0
    focus: false
    closePolicy: Popup.NoAutoClose
    padding: 4
    // Wide enough for the longest name (measured, not taken from the rows).
    readonly property real longest: {
        let widest = hintMetrics.advanceWidth(I18n.tr("compose.suggestionsHint"))
        for (let i = 0; i < items.length; i++)
            widest = Math.max(widest, metrics.advanceWidth(items[i]))
        return widest
    }
    width: Math.max(220, Math.min(440, longest + 32))

    FontMetrics {
        id: hintMetrics
        font.family: Theme.sans
        font.pixelSize: 11
    }
    FontMetrics {
        id: metrics
        font.family: Theme.mono
        font.pixelSize: 12
    }
    x: target ? Math.max(0, Math.min(target.cursorRectangle.x - 8, target.width - width)) : 0
    y: target ? target.cursorRectangle.y - height - 6 : 0

    background: Rectangle {
        radius: 8
        color: Theme.panel
        border.color: Theme.border
    }

    contentItem: Column {
        spacing: 2
        Accessible.role: Accessible.List
        Accessible.name: I18n.tr("compose.suggestions")
        ListView {
            id: list
            width: root.availableWidth
            height: contentHeight
            interactive: false
            model: root.items
            currentIndex: root.current
            delegate: Rectangle {
                id: row
                required property int index
                required property string modelData
                readonly property bool selected: index === root.current
                width: list.width
                height: 26
                radius: 5
                color: selected ? Theme.accentSoft : (hover.hovered ? Theme.sunken : "transparent")
                Accessible.role: Accessible.ListItem
                Accessible.name: row.modelData
                Accessible.selected: row.selected
                HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
                TapHandler { onTapped: root.picked(row.index) }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    x: 8
                    width: parent.width - 16
                    text: row.modelData
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    font.family: Theme.mono
                    font.pixelSize: 12
                    color: row.selected ? Theme.accent : Theme.text
                }
            }
        }
        Text {
            x: 8
            width: list.width - 16
            text: I18n.tr("compose.suggestionsHint")
            elide: Text.ElideRight
            font.family: Theme.sans
            font.pixelSize: 11
            color: Theme.subtle
        }
    }
}
