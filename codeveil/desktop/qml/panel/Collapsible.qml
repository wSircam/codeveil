import QtQuick
import QtQuick.Layouts
import "../theme"

// A details-like block: a clickable header and content that shows when open.
// `boxed`: drawn as a bordered card, so it is clear where the block starts
// and ends (the parts of the send preview).
Rectangle {
    id: root
    property string title: ""
    property string meta: ""
    // A second, smaller line under the title (a file box: the alias the AI
    // sees, its side and size), so the title line stays short.
    property string subtitle: ""
    // Controls at the right end of the subtitle line (a file box's
    // language selector); they take clicks, the rest of the header folds.
    property alias trailing: trailingRow.data
    property bool mono: false
    property bool open: false
    property bool boxed: false
    // Opacity of the title and meta (the review card fades them on a swap).
    property real labelOpacity: 1
    // A red badge at the top right (e.g. "2 leaks") and a red border: this
    // block holds something to look at.
    property string badge: ""
    property bool alert: badge !== ""
    default property alias content: body.data
    readonly property int pad: boxed ? 8 : 0

    implicitHeight: inner.implicitHeight + pad * 2
    radius: Theme.radius
    color: boxed ? Theme.raised : "transparent"
    border.width: boxed ? (root.alert ? 2 : 1) : 0
    border.color: root.alert ? Theme.error : (root.open ? Theme.borderStrong : Theme.border)

    ColumnLayout {
    id: inner
    x: root.pad
    y: root.pad
    width: root.width - root.pad * 2
    spacing: 4

    Item {
        Layout.fillWidth: true
        implicitHeight: headerRow.implicitHeight + 6
                        + (subtitleText.visible ? Math.max(subtitleText.implicitHeight,
                                                           trailingRow.implicitHeight) + 2 : 0)
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: [root.title, root.subtitle, root.badge].filter(t => t !== "").join(", ")
        Keys.onSpacePressed: root.open = !root.open
        Keys.onReturnPressed: root.open = !root.open
        Keys.onEnterPressed: root.open = !root.open

        Rectangle {
            anchors.fill: parent
            anchors.rightMargin: parent.width - Math.max(headerRow.width, subtitleText.visible ? subtitleText.x + subtitleText.implicitWidth : 0) - 4
            anchors.leftMargin: -2
            radius: Theme.radius
            color: "transparent"
            border.width: 2
            border.color: Theme.focusRing
            visible: parent.activeFocus
        }
        Row {
            id: headerRow
            y: 3
            spacing: 6
            Text {
                id: arrow
                text: root.open ? "\u25BE" : "\u25B8"
                color: Theme.subtle
                font.pixelSize: Theme.fontBody
            }
            Text {
                id: titleText
                text: root.title
                // A long title (a file box: alias and real name) is cut in
                // the middle so its meta and badge stay in view.
                width: Math.min(implicitWidth, Math.max(40, inner.width - 24
                                - (metaText.visible ? metaText.implicitWidth + 6 : 0)
                                - (badgeBox.visible ? badgeBox.implicitWidth + 12 : 0)))
                elide: Text.ElideMiddle
                opacity: root.labelOpacity
                font.family: root.mono ? Theme.mono : Theme.sans
                font.pixelSize: Theme.fontBody
                font.weight: Font.Medium
                color: Theme.text
            }
            Text {
                id: metaText
                visible: root.meta !== ""
                text: root.meta
                opacity: root.labelOpacity
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                color: Theme.subtle
            }
        }
        Rectangle {
            id: badgeBox
            visible: root.badge !== ""
            // Top right of the block, centered on the title line.
            anchors.right: parent.right
            y: headerRow.y + titleText.y + Math.round((titleText.height - height) / 2)
            implicitWidth: badgeText.implicitWidth + 12
            implicitHeight: badgeText.implicitHeight + 4
            radius: height / 2
            color: Theme.error
            opacity: root.labelOpacity
            Text {
                id: badgeText
                anchors.centerIn: parent
                text: root.badge
                font.family: Theme.sans
                font.pixelSize: 11
                font.weight: Font.DemiBold
                color: Theme.textOnAccent
            }
        }
        Text {
            id: subtitleText
            visible: root.subtitle !== ""
            x: arrow.width + headerRow.spacing
            y: headerRow.y + headerRow.implicitHeight + 2
            width: Math.min(implicitWidth, inner.width - x
                            - (trailingRow.implicitWidth > 0 ? trailingRow.implicitWidth + 8 : 0))
            elide: Text.ElideMiddle
            text: root.subtitle
            opacity: root.labelOpacity
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: root.open = !root.open
        }
        Row {
            id: trailingRow
            anchors.right: parent.right
            y: subtitleText.visible
               ? subtitleText.y + Math.round((subtitleText.height - height) / 2) : headerRow.y
            spacing: 6
        }
    }

    ColumnLayout {
        id: body
        visible: root.open
        Layout.fillWidth: true
        Layout.leftMargin: root.boxed ? 0 : 14
        spacing: 2
    }
}
}
