import QtQuick
import QtQuick.Controls
import "../theme"
import "../components"

// One chip of the composer: a snippet, an attached file (with its line
// range) or an image. A snippet shows "name - Language - Variant" (the
// variant only when not generic) and the "auto" tag when the variant was
// detected. A click opens the snippet dialog; x removes it.
Rectangle {
    id: chip
    // Filled by the Repeater from the composer.attachments model roles.
    required property int index
    required property string name
    required property string kind
    required property string range
    required property var detail
    required property var pill
    required property bool auto
    property bool removable: true
    signal openRequested()
    signal removeRequested()

    readonly property string detailText: {
        const lines = Msg.tr(chip.detail)
        return chip.range !== "" ? chip.range + " (" + lines + ")" : lines
    }
    readonly property string pillText: chip.kind === "image" ? chip.name : Msg.tr(chip.pill)

    height: 26
    width: chipRow.implicitWidth + 14
    radius: 6
    color: openArea.hovered && chip.kind !== "image" ? Theme.border : Theme.sunken
    border.width: activeFocus ? 2 : 0
    border.color: Theme.focusRing
    Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.fastMs } }

    // Images cannot be opened: no tab stop on them (the remove button still is one).
    activeFocusOnTab: chip.kind !== "image"
    Keys.onReturnPressed: if (chip.kind !== "image") chip.openRequested()
    Keys.onEnterPressed: if (chip.kind !== "image") chip.openRequested()
    Keys.onSpacePressed: if (chip.kind !== "image") chip.openRequested()
    Accessible.onPressAction: if (chip.kind !== "image") chip.openRequested()

    Accessible.role: Accessible.Button
    Accessible.name: chip.pillText + " " + chip.detailText
                     + (chip.auto ? " " + I18n.tr("language.auto") : "")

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
            text: chip.pillText
            textFormat: Text.PlainText
            font.family: Theme.mono
            font.pixelSize: 12
            color: Theme.text
        }
        Badge {
            anchors.verticalCenter: parent.verticalCenter
            visible: chip.auto
            text: I18n.tr("language.auto")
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
