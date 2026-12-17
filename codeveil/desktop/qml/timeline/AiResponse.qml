import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// AI response without a box: discreet "Response N - model" label, the
// collapsible reasoning, the body (rich text parts and code blocks) and the
// collapsible restoration notices. Open/closed state is kept by the bridge,
// keyed by turn, so it survives reloads.
Item {
    id: root
    property int number: 0
    property int turn: 0
    property string model: ""
    property string reasoning: ""
    property var parts: []
    property var notices: []
    // How long the answer took: {key, params} ({} when unknown).
    property var timing: ({})
    // Restored markdown of the whole answer (the right-click copy).
    property string text: ""

    implicitHeight: col.implicitHeight

    function noticeText(n) {
        if (!n)
            return ""
        if (n.key)
            return I18n.tr(n.key, n.params || {})
        return n.text || ""
    }

    TapHandler {
        acceptedButtons: Qt.RightButton
        onTapped: responseMenu.popup()
    }
    MessageMenu {
        id: responseMenu
        text: root.text
        copyLabel: I18n.tr("timeline.copyResponse")
    }

    ColumnLayout {
        id: col
        width: parent.width
        spacing: 10

        Text {
            text: I18n.tr("timeline.response", { number: root.number })
                  + (root.model !== "" ? " - " + root.model : "")
                  + (root.timing && root.timing.key
                     ? " \u00b7 " + I18n.tr(root.timing.key, root.timing.params || {}) : "")
            textFormat: Text.PlainText
            elide: Text.ElideRight
            Layout.fillWidth: true
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }

        Section {
            id: reasoningSection
            Layout.fillWidth: true
            visible: root.reasoning !== ""
            open: false
            title: I18n.tr("timeline.reasoning")
            Component.onCompleted: open = timeline.isExpanded("reasoning/" + root.turn)
            onOpenChanged: timeline.setExpanded("reasoning/" + root.turn, open)
            TextEdit {
                Layout.fillWidth: true
                Layout.leftMargin: 18
                text: root.reasoning
                textFormat: TextEdit.PlainText
                readOnly: true
                selectByMouse: true
                activeFocusOnPress: false
                // A click leaves the focus where it is (the message box), but a
                // selection takes it, so Ctrl+C copies just the selected part.
                onSelectedTextChanged: if (selectedText !== "" && !activeFocus) forceActiveFocus(Qt.MouseFocusReason)
                wrapMode: TextEdit.Wrap
                font.family: Theme.sans
                font.pixelSize: 13
                font.italic: true
                color: Theme.subtle
                selectionColor: Theme.accent
                selectedTextColor: Theme.textOnAccent
            }
        }

        Repeater {
            model: root.parts
            delegate: Loader {
                id: part
                required property var modelData
                Layout.fillWidth: true
                sourceComponent: modelData.type === "code" ? codeC : richC
                Component {
                    id: richC
                    RichBlock {
                        width: part.width
                        html: part.modelData.html || ""
                    }
                }
                Component {
                    id: codeC
                    CodeBlock {
                        width: part.width
                        code: part.modelData.code || ""
                        lang: part.modelData.lang || ""
                        name: part.modelData.name || ""
                        turn: root.turn
                        index: part.modelData.index !== undefined ? part.modelData.index : -1
                        language: part.modelData.language || ""
                        variant: part.modelData.variant || ""
                        auto: part.modelData.auto === true
                        unknown: part.modelData.unknown === true
                    }
                }
            }
        }

        Section {
            Layout.fillWidth: true
            visible: root.notices.length > 0
            open: false
            title: I18n.tr("timeline.restoreWarnings", { count: root.notices.length })
            Component.onCompleted: open = timeline.isExpanded("notices/" + root.turn)
            onOpenChanged: timeline.setExpanded("notices/" + root.turn, open)
            Repeater {
                model: root.notices
                delegate: Text {
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.leftMargin: 18
                    text: String.fromCharCode(0x2022) + " " + root.noticeText(modelData)
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    font.family: Theme.sans
                    font.pixelSize: 13
                    color: Theme.subtle
                }
            }
        }
    }
}
