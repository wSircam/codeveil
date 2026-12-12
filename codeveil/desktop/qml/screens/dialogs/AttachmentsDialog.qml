import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../theme"
import "../../components"

// Files found after "Files..." or "Folder...": choose which become snippets
// and the name each one travels with (base name only, never the path).
Popup {
    id: dlg
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    padding: 0
    width: Math.min(980, parent ? parent.width - 48 : 980)
    height: Math.min(640, parent ? parent.height - 48 : 640)
    closePolicy: Popup.CloseOnEscape

    readonly property bool withLocation: composer.selectionWithLocation
    readonly property int colInclude: 64
    readonly property int colLines: 64
    readonly property int colSize: 80
    readonly property int colLocation: withLocation ? 180 : 0

    // Closing without adding drops the rows and their texts.
    onClosed: composer.cancelSelection()

    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; easing.type: Theme.ease; duration: Theme.animMs }
        NumberAnimation { property: "scale"; from: 0.97; to: 1; duration: Theme.animMs; easing.type: Theme.ease }
    }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; easing.type: Theme.easeExit; duration: Theme.animMs } }
    Overlay.modal: Rectangle { color: "#66000000" }
    background: Rectangle {
        radius: Theme.radiusLarge
        color: Theme.bg
        border.color: Theme.border
    }

    component HeaderText: Text {
        font.family: Theme.sans
        font.pixelSize: Theme.fontSmall
        font.weight: Font.Medium
        color: Theme.subtle
        elide: Text.ElideRight
    }

    component CellText: Text {
        font.family: Theme.sans
        font.pixelSize: Theme.fontSmall
        color: Theme.text
        elide: Text.ElideRight
    }

    contentItem: ColumnLayout {
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 16
            Text {
                Layout.fillWidth: true
                text: I18n.tr("attach.dialogTitle")
                font.family: Theme.sans
                font.pixelSize: 16
                font.weight: Font.DemiBold
                color: Theme.text
            }
            IconButton {
                iconName: "close"
                tip: I18n.tr("attach.closeWithoutAdding")
                Accessible.name: tip
                onClicked: dlg.close()
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.margins: 16
            spacing: 8

            Text {
                Layout.fillWidth: true
                text: Msg.tr(composer.selectionSummary)
                wrapMode: Text.Wrap
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                color: Theme.subtle
            }
            Text {
                Layout.fillWidth: true
                text: I18n.tr("desktop.composer.privacyNote")
                wrapMode: Text.Wrap
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                color: Theme.subtle
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: 8
                color: Theme.panel
                border.color: Theme.border
                clip: true

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 1
                    spacing: 0

                    // Column headers
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 32
                        Layout.leftMargin: 10
                        Layout.rightMargin: 10
                        spacing: 8
                        HeaderText { Layout.preferredWidth: dlg.colInclude; text: I18n.tr("attach.colInclude") }
                        HeaderText { Layout.preferredWidth: 220; Layout.fillWidth: true; text: I18n.tr("attach.colName") }
                        HeaderText { Layout.preferredWidth: dlg.colLines; text: I18n.tr("attach.colLines") }
                        HeaderText { Layout.preferredWidth: dlg.colSize; text: I18n.tr("attach.colSize") }
                        HeaderText {
                            Layout.preferredWidth: dlg.colLocation
                            visible: dlg.withLocation
                            text: I18n.tr("attach.colLocation")
                        }
                        HeaderText { Layout.preferredWidth: 220; Layout.fillWidth: true; text: I18n.tr("attach.colNotices") }
                    }
                    Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }

                    ListView {
                        id: rows
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        model: composer.selection
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: AppScrollBar {}
                        Accessible.name: I18n.tr("attach.tableCaption")

                        delegate: Rectangle {
                            id: rowItem
                            required property int index
                            required property string name
                            required property string location
                            required property string lines
                            required property string size
                            required property bool checked
                            required property bool blocked
                            required property var notices
                            required property var error

                            width: rows.width
                            // Grow with the whole warning column (notice and name error stacked),
                            // not only the notice, so both fit without overlapping.
                            height: Math.max(40, warnings.implicitHeight + 16)
                            color: index % 2 === 1 ? Theme.bg : "transparent"

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 10
                                anchors.rightMargin: 10
                                spacing: 8

                                Item {
                                    Layout.preferredWidth: dlg.colInclude
                                    Layout.fillHeight: true
                                    CheckBox {
                                        id: check
                                        anchors.verticalCenter: parent.verticalCenter
                                        checked: rowItem.checked
                                        objectName: "attachInclude"
                                        enabled: !rowItem.blocked
                                        padding: 0
                                        // The style sizes a CheckBox by its content item and
                                        // padding, not its indicator: with no text and no
                                        // padding it would be 0 px wide and take no clicks.
                                        implicitWidth: indicator.implicitWidth
                                        implicitHeight: indicator.implicitHeight
                                        Accessible.name: I18n.tr("attach.includeLabel",
                                                                 { number: rowItem.index + 1, name: rowItem.name })
                                        onToggled: {
                                            composer.setRowChecked(rowItem.index, checked)
                                            check.checked = Qt.binding(() => rowItem.checked)
                                        }
                                        indicator: Rectangle {
                                            implicitWidth: 18
                                            implicitHeight: 18
                                            radius: 4
                                            color: check.checked ? Theme.accent : Theme.panel
                                            border.color: check.checked ? Theme.accent : Theme.border
                                            opacity: check.enabled ? 1 : 0.4
                                            Icon {
                                                anchors.centerIn: parent
                                                visible: check.checked
                                                name: "check"
                                                size: 12
                                                color: Theme.textOnAccent
                                            }
                                        }
                                        contentItem: Item {}
                                    }
                                }
                                AppField {
                                    Layout.preferredWidth: 220
                                    Layout.fillWidth: true
                                    implicitHeight: 28
                                    mono: true
                                    text: rowItem.name
                                    enabled: !rowItem.blocked
                                    Accessible.name: I18n.tr("attach.nameLabel", { number: rowItem.index + 1 })
                                    onTextEdited: composer.setRowName(rowItem.index, text)
                                }
                                CellText { Layout.preferredWidth: dlg.colLines; text: rowItem.lines }
                                CellText { Layout.preferredWidth: dlg.colSize; text: rowItem.size }
                                CellText {
                                    Layout.preferredWidth: dlg.colLocation
                                    visible: dlg.withLocation
                                    text: rowItem.location || "-"
                                    color: Theme.subtle
                                }
                                ColumnLayout {
                                    id: warnings
                                    Layout.preferredWidth: 220
                                    Layout.fillWidth: true
                                    spacing: 2
                                    Text {
                                        id: noticeText
                                        Layout.fillWidth: true
                                        visible: text !== ""
                                        text: (rowItem.notices || []).map(n => Msg.tr(n)).join(" ")
                                        wrapMode: Text.Wrap
                                        font.family: Theme.sans
                                        font.pixelSize: 11
                                        color: Theme.subtle
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        visible: text !== ""
                                        text: Msg.tr(rowItem.error)
                                        wrapMode: Text.Wrap
                                        font.family: Theme.sans
                                        font.pixelSize: 11
                                        color: Theme.error
                                    }
                                }
                            }
                        }
                    }
                }
            }

            Text {
                Layout.fillWidth: true
                text: {
                    const status = Msg.tr(composer.selectionStatus)
                    const blocker = Msg.tr(composer.selectionBlocker)
                    return blocker ? status + " " + blocker : status
                }
                wrapMode: Text.Wrap
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                color: composer.selectionCanAdd ? Theme.subtle : Theme.error
                Accessible.role: Accessible.StaticText
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AccentButton {
                    outlined: true
                    text: I18n.tr("attach.checkAll")
                    onClicked: composer.checkAll(true)
                }
                AccentButton {
                    outlined: true
                    text: I18n.tr("attach.uncheckAll")
                    onClicked: composer.checkAll(false)
                }
                Item { Layout.fillWidth: true }
                AccentButton {
                    outlined: true
                    text: I18n.tr("common.cancel")
                    onClicked: dlg.close()
                }
                AccentButton {
                    text: I18n.tr("attach.addSelected")
                    enabled: composer.selectionCanAdd
                    onClicked: if (composer.addSelection()) dlg.close()
                }
            }
        }
    }
}
