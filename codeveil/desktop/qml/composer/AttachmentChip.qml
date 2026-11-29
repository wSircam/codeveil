import QtQuick
import QtQuick.Controls
import "../theme"
import "../components"
import "msg.js" as Msg

// One chip of the composer: a snippet, an attached file (with its line
// range) or an image. A click opens the snippet dialog; x removes it.
Rectangle {
    id: chip
    // Filled by the Repeater from the composer.attachments model roles.
    required property int index
    required property string name
    required property string kind
    required property string range
    required property var detail
    property bool removable: true
    signal openRequested()
    signal removeRequested()

    readonly property string detailText: {
        const lines = Msg.tr(chip.detail)
        return chip.range !== "" ? chip.range + " (" + lines + ")" : lines
    }

    height: 26
    width: chipRow.implicitWidth + 14
    radius: 6
    color: openArea.hovered && chip.kind !== "image" ? Theme.border : Theme.sunken
    Behavior on color { ColorAnimation { duration: 90 } }

    Accessible.role: Accessible.Button
    Accessible.name: chip.name + " " + chip.detailText

    HoverHandler {
        id: openArea
        cursorShape: chip.kind !== "image" ? Qt.PointingHandCursor : Qt.ArrowCursor
    }
    TapHandler {
        enabled: chip.kind !== "image"
        onTapped: chip.openRequested()
    }

    Row {
        id: chipRow
        anchors.verticalCenter: parent.verticalCenter
        x: 8
        spacing: 6
        Icon {
            anchors.verticalCenter: parent.verticalCenter
            name: "file"
            size: 13
            color: Theme.subtle
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: chip.name
            font.family: Theme.mono
            font.pixelSize: 12
            color: Theme.text
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: chip.detailText
            font.family: Theme.sans
            font.pixelSize: 11
            color: Theme.subtle
        }
        IconButton {
            anchors.verticalCenter: parent.verticalCenter
            implicitWidth: 18
            implicitHeight: 18
            iconSize: 10
            iconName: "close"
            visible: chip.removable
            tip: chip.kind === "image"
                 ? I18n.tr("images.removeLabel", { name: chip.name })
                 : I18n.tr("snippet.removeLabel", { name: chip.name })
            Accessible.name: tip
            onClicked: chip.removeRequested()
        }
    }
}
