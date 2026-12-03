import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"
import "../panel"

// Right column: preview before sending and last send review. Width is set by
// the parent (appState.panelWidth) and changed by the handle on its left edge.
Rectangle {
    id: root
    color: Theme.bg

    PanelHandle {
        height: parent.height
        z: 2
    }

    Flickable {
        id: flick
        anchors.fill: parent
        anchors.leftMargin: 16
        anchors.rightMargin: 14
        anchors.topMargin: 14
        contentWidth: width
        contentHeight: column.implicitHeight + 14
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: AppScrollBar {}

        // The preview is the first thing in the panel: bring it into view.
        Connections {
            target: review
            function onPreviewVisibleChanged() { if (review.previewVisible) flick.contentY = 0 }
        }

        ColumnLayout {
            id: column
            width: flick.width
            spacing: 12

            PreviewCard { Layout.fillWidth: true }

            Card {
                Layout.fillWidth: true
                Text {
                    text: I18n.tr("review.lastSendTitle")
                    font.family: Theme.sans
                    font.pixelSize: 14
                    font.weight: Font.DemiBold
                    color: Theme.text
                }
                ReviewView {
                    Layout.fillWidth: true
                    report: review.lastReview
                }
            }
        }
    }
}
