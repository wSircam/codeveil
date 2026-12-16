import QtQuick
import QtQuick.Controls
import "../theme"

// Primary (accent filled) button; set outlined: true for the secondary look.
Button {
    id: root
    property bool outlined: false
    property string iconName: ""
    // Labels the button can switch between (e.g. "Copy" / "Copied"): its
    // width fits the widest one, so it does not change size on click.
    property var sizeTexts: []

    function widestLabel() {
        let widest = 0
        for (let i = 0; i < sizeTexts.length; i++)
            widest = Math.max(widest, Math.ceil(labelMetrics.advanceWidth(sizeTexts[i])))
        return widest
    }

    FontMetrics {
        id: labelMetrics
        font.family: Theme.sans
        font.pixelSize: Theme.fontBody
        font.weight: Font.Medium
    }

    implicitHeight: 32
    implicitWidth: Math.max(row.implicitWidth,
                            root.widestLabel() + (root.iconName !== "" ? 20 : 0)) + 28
    hoverEnabled: true
    focusPolicy: Qt.TabFocus

    background: Rectangle {
        radius: Theme.radius
        color: root.outlined
               ? (root.down ? Theme.border : (root.hovered ? Theme.cardHover : "transparent"))
               : (root.down || root.hovered ? Theme.accentHover : Theme.accent)
        border.width: root.visualFocus ? 2 : (root.outlined ? 1 : 0)
        border.color: root.visualFocus ? Theme.focusRing : Theme.border
        opacity: root.enabled ? 1 : 0.5
        Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.hoverMs } }
    }
    contentItem: Item {
        // The control stretches contentItem to its own width, so the row is
        // centered inside a plain item instead of being the contentItem itself.
        implicitWidth: row.implicitWidth
        implicitHeight: row.implicitHeight
        Row {
            id: row
            spacing: 6
            anchors.centerIn: parent
            Icon {
                visible: root.iconName !== ""
                anchors.verticalCenter: parent.verticalCenter
                name: root.iconName
                size: 14
                color: root.outlined ? Theme.text : Theme.textOnAccent
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: root.text
                font.family: Theme.sans
                font.pixelSize: Theme.fontBody
                font.weight: Font.Medium
                color: root.outlined ? Theme.text : Theme.textOnAccent
            }
        }
    }
}
