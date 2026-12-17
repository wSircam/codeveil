import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Compact attachments indicator: the list lives in the
// Context panel (Files tab) so many files do not crowd the box.
AbstractButton {
    id: filesIndicator
    objectName: "filesIndicator"
    visible: composer.attachments.count > 0
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    implicitHeight: 26
    implicitWidth: filesRow.implicitWidth + 16
    // Pull request files that were not sent: the chip says how
    // many in red and opens the Context panel, which says why.
    readonly property int skipped: composer.prSkipped.length
    onClicked: appState.showContext("files")
    Accessible.name: I18n.tr("compose.files", { count: composer.attachments.shownCount })
                     + (skipped > 0 ? ", " + I18n.tr("compose.filesSkipped", { count: skipped }) : "")
    Accessible.description: skipped > 0 ? I18n.tr("compose.filesSkippedLabel")
                                        : I18n.tr("compose.filesLabel")
    ToolTip.visible: hovered
    ToolTip.text: skipped > 0 ? I18n.tr("compose.filesSkippedLabel") : I18n.tr("compose.filesLabel")
    ToolTip.delay: 600
    // Blinks when pull request files were not sent (and the
    // send was held): the border pulses three times.
    property real pulse: 0
    SequentialAnimation {
        id: skippedBlink
        loops: 3
        NumberAnimation { target: filesIndicator; property: "pulse"; to: 1; duration: 260; easing.type: Easing.OutQuad }
        NumberAnimation { target: filesIndicator; property: "pulse"; to: 0; duration: 260; easing.type: Easing.InQuad }
    }
    Connections {
        target: composer
        function onSkippedAttention() { skippedBlink.restart() }
    }
    background: Rectangle {
        radius: 6
        color: filesIndicator.pulse > 0
               ? Qt.rgba(Theme.error.r, Theme.error.g, Theme.error.b, 0.28 * filesIndicator.pulse)
               : (filesIndicator.hovered ? Theme.border : Theme.sunken)
        border.width: filesIndicator.visualFocus ? 2 : (filesIndicator.skipped > 0 ? 1 + filesIndicator.pulse : 0)
        border.color: filesIndicator.visualFocus ? Theme.focusRing : Theme.error
        Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.hoverMs } }
    }
    contentItem: Item {
        implicitWidth: filesRow.implicitWidth
        implicitHeight: filesRow.implicitHeight
        Row {
            id: filesRow
            anchors.centerIn: parent
            spacing: 6
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                name: "file"
                size: 13
                color: Theme.subtle
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: I18n.tr("compose.files", { count: composer.attachments.shownCount })
                font.family: Theme.sans
                font.pixelSize: 12
                color: Theme.text
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                visible: filesIndicator.skipped > 0
                text: "\u00b7 " + I18n.tr("compose.filesSkipped", { count: filesIndicator.skipped })
                font.family: Theme.sans
                font.pixelSize: 12
                color: Theme.error
            }
            Icon {
                anchors.verticalCenter: parent.verticalCenter
                name: "panel"
                size: 13
                color: Theme.subtle
            }
        }
    }
}
