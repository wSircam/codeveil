import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../theme"
import "../../components"

// Create or edit a snippet: file name, type, code and, for a snippet attached
// from a file, the line range (only the chosen segment travels).
Popup {
    id: dlg
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    padding: 0
    width: Math.min(720, parent ? parent.width - 48 : 720)
    height: Math.min(600, parent ? parent.height - 48 : 600)
    closePolicy: Popup.CloseOnEscape

    property int index: -1
    property var info: ({})
    property var errorMsg: null

    // index -1 creates a new snippet.
    function openFor(i) {
        dlg.index = i
        dlg.info = composer.snippetInfo(i)
        dlg.errorMsg = null
        nameField.text = dlg.info.name || ""
        typeCombo.currentIndex = dlg.info.typeIndex || 0
        fromField.text = dlg.info.from || ""
        toField.text = dlg.info.to || ""
        codeArea.text = dlg.info.code || ""
        dlg.open()
        nameField.forceActiveFocus()
    }

    function updateSegment() {
        if (!dlg.info.attachment) return
        const segment = composer.snippetSegment(dlg.index, fromField.text, toField.text)
        dlg.errorMsg = segment.error || null
        if (segment.code !== undefined) codeArea.text = segment.code
    }

    function save() {
        const types = dlg.info.types || []
        const result = composer.saveSnippet(dlg.index, nameField.text,
                                            types[typeCombo.currentIndex] || "",
                                            codeArea.text, fromField.text, toField.text)
        if (result.error) {
            dlg.errorMsg = result.error
            nameField.forceActiveFocus()
            return
        }
        dlg.close()
    }

    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.animMs }
        NumberAnimation { property: "scale"; from: 0.97; to: 1; duration: Theme.animMs; easing.type: Easing.OutCubic }
    }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Theme.animMs } }
    Overlay.modal: Rectangle { color: "#66000000" }
    background: Rectangle {
        radius: Theme.radiusLarge
        color: Theme.bg
        border.color: Theme.border
    }

    contentItem: ColumnLayout {
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 16
            Text {
                Layout.fillWidth: true
                text: dlg.info.isNew === false ? I18n.tr("snippet.editTitle") : I18n.tr("snippet.newTitle")
                font.family: Theme.sans
                font.pixelSize: 16
                font.weight: Font.DemiBold
                color: Theme.text
            }
            IconButton {
                iconName: "close"
                tip: I18n.tr("common.closeWithoutSaving")
                Accessible.name: tip
                onClicked: dlg.close()
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.margins: 16
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 4
                    Text {
                        text: I18n.tr("snippet.fileName")
                        font.family: Theme.sans
                        font.pixelSize: Theme.fontSmall
                        color: Theme.subtle
                    }
                    AppField {
                        id: nameField
                        Layout.fillWidth: true
                        mono: true
                        placeholderText: I18n.tr("snippet.aliasExample")
                        Accessible.name: I18n.tr("snippet.fileName")
                        onAccepted: dlg.save()
                    }
                }
                ColumnLayout {
                    spacing: 4
                    Text {
                        text: I18n.tr("snippet.type")
                        font.family: Theme.sans
                        font.pixelSize: Theme.fontSmall
                        color: Theme.subtle
                    }
                    AppCombo {
                        id: typeCombo
                        implicitWidth: 110
                        model: dlg.info.types || []
                        Accessible.name: I18n.tr("snippet.type")
                    }
                }
            }

            // Line range: only for snippets attached from a file.
            ColumnLayout {
                Layout.fillWidth: true
                visible: dlg.info.attachment === true
                spacing: 4
                RowLayout {
                    spacing: 12
                    ColumnLayout {
                        spacing: 4
                        Text {
                            text: I18n.tr("range.from")
                            font.family: Theme.sans
                            font.pixelSize: Theme.fontSmall
                            color: Theme.subtle
                        }
                        AppField {
                            id: fromField
                            implicitWidth: 110
                            mono: true
                            inputMethodHints: Qt.ImhDigitsOnly
                            Accessible.name: I18n.tr("range.from")
                            onTextEdited: dlg.updateSegment()
                        }
                    }
                    ColumnLayout {
                        spacing: 4
                        Text {
                            text: I18n.tr("range.to")
                            font.family: Theme.sans
                            font.pixelSize: Theme.fontSmall
                            color: Theme.subtle
                        }
                        AppField {
                            id: toField
                            implicitWidth: 110
                            mono: true
                            inputMethodHints: Qt.ImhDigitsOnly
                            Accessible.name: I18n.tr("range.to")
                            onTextEdited: dlg.updateSegment()
                        }
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: Msg.tr(dlg.info.note)
                    wrapMode: Text.Wrap
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontSmall
                    color: Theme.subtle
                }
            }

            Text {
                text: I18n.tr("snippet.code")
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                color: Theme.subtle
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 120
                radius: Theme.radius
                color: dlg.info.attachment === true ? Theme.sunken : Theme.panel
                border.width: codeArea.activeFocus ? 2 : 1
                border.color: codeArea.activeFocus ? Theme.accent : Theme.border

                ScrollView {
                    anchors.fill: parent
                    anchors.margins: 6
                    ScrollBar.vertical: AppScrollBar {}
                    TextArea {
                        id: codeArea
                        readOnly: dlg.info.attachment === true
                        wrapMode: TextArea.NoWrap
                        font.family: Theme.mono
                        font.pixelSize: 13
                        color: Theme.text
                        selectionColor: Theme.accent
                        selectedTextColor: Theme.textOnAccent
                        selectByMouse: true
                        background: null
                        Accessible.name: I18n.tr("snippet.code")
                    }
                }
            }

            Text {
                Layout.fillWidth: true
                visible: text !== ""
                text: Msg.tr(dlg.errorMsg)
                wrapMode: Text.Wrap
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                color: Theme.error
                Accessible.role: Accessible.AlertMessage
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Item { Layout.fillWidth: true }
                AccentButton {
                    outlined: true
                    visible: dlg.info.isNew === false
                    text: I18n.tr("common.remove")
                    onClicked: {
                        composer.removeAttachment(dlg.index)
                        dlg.close()
                    }
                }
                AccentButton {
                    text: dlg.info.isNew === false ? I18n.tr("common.save") : I18n.tr("snippet.add")
                    onClicked: dlg.save()
                }
            }
        }
    }
}
