import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Rounded message box with its toolbar. Placeholder: no behavior yet.
// Owned by the composer work package (attachments, selectors, sending).
Item {
    id: root
    implicitHeight: box.height + 28

    Rectangle {
        id: box
        x: (parent.width - width) / 2
        y: 8
        width: Math.min(920, parent.width - 48)
        height: inner.implicitHeight + 24
        radius: 16
        color: Theme.panel
        border.width: field.activeFocus ? 2 : 1
        border.color: field.activeFocus ? Theme.accent : Theme.border
        Behavior on border.color { ColorAnimation { duration: 120 } }

        ColumnLayout {
            id: inner
            x: 14
            y: 12
            width: parent.width - 28
            spacing: 8

            TextArea {
                id: field
                Layout.fillWidth: true
                Layout.preferredHeight: 44
                placeholderText: I18n.tr("desktop.composer.placeholder")
                placeholderTextColor: Theme.subtle
                wrapMode: TextArea.Wrap
                padding: 0
                leftPadding: 2
                font.family: Theme.mono
                font.pixelSize: 13
                color: Theme.text
                selectionColor: Theme.accent
                selectedTextColor: Theme.textOnAccent
                selectByMouse: true
                background: null
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 4

                IconButton {
                    iconName: "plus"
                    tip: I18n.tr("desktop.composer.attach")
                }

                AppCombo {
                    compact: true
                    implicitWidth: 130
                    model: [I18n.tr("desktop.composer.model")]
                }

                AppCombo {
                    compact: true
                    implicitWidth: 120
                    model: [I18n.tr("desktop.composer.reasoning")]
                }

                Item { Layout.fillWidth: true }

                Rectangle {
                    implicitWidth: 32
                    implicitHeight: 32
                    radius: 16
                    color: Theme.accent
                    opacity: 0.5
                    Icon {
                        anchors.centerIn: parent
                        name: "arrowUp"
                        size: 16
                        color: Theme.textOnAccent
                    }
                    ToolTip.visible: sendHover.hovered
                    ToolTip.text: I18n.tr("desktop.composer.send")
                    ToolTip.delay: 600
                    HoverHandler { id: sendHover }
                }
            }
        }
    }
}
