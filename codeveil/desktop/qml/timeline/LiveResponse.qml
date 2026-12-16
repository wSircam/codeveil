import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// Provisional response while the model answers: "Reasoning..." open while
// only reasoning arrives, then closed (unless the user toggled it) and the
// text as plain text. The real turn replaces it when the send finishes.
Item {
    id: root
    property string reasoning: ""
    property string text: ""
    property bool touched: false
    property bool settingOpen: false

    implicitHeight: col.implicitHeight

    onTextChanged: {
        if (text !== "" && !touched && reasoningSection.open) {
            settingOpen = true
            reasoningSection.open = false
            settingOpen = false
        }
    }

    ColumnLayout {
        id: col
        width: parent.width
        spacing: 10

        Row {
            spacing: 8
            Rectangle {
                width: 7; height: 7; radius: 4
                anchors.verticalCenter: parent.verticalCenter
                color: Theme.accent
                SequentialAnimation on opacity {
                    running: timeline.animations
                    loops: Animation.Infinite
                    NumberAnimation { to: 0.25; easing.type: Theme.easeLoop; duration: 450 }
                    NumberAnimation { to: 1; easing.type: Theme.easeLoop; duration: 450 }
                }
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: I18n.tr("live.inProgress")
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                color: Theme.subtle
            }
        }

        Section {
            id: reasoningSection
            Layout.fillWidth: true
            visible: root.reasoning !== ""
            open: true
            title: I18n.tr(root.text !== "" ? "timeline.reasoning" : "live.reasoning")
            onOpenChanged: if (!root.settingOpen) root.touched = true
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

        TextEdit {
            Layout.fillWidth: true
            visible: root.text !== ""
            text: root.text
            textFormat: TextEdit.PlainText
            readOnly: true
            selectByMouse: true
            activeFocusOnPress: false
            // A click leaves the focus where it is (the message box), but a
            // selection takes it, so Ctrl+C copies just the selected part.
            onSelectedTextChanged: if (selectedText !== "" && !activeFocus) forceActiveFocus(Qt.MouseFocusReason)
            wrapMode: TextEdit.Wrap
            font.family: Theme.sans
            font.pixelSize: 14
            color: Theme.text
            selectionColor: Theme.accent
            selectedTextColor: Theme.textOnAccent
        }
    }
}
