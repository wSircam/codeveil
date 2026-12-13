import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Preview before sending. Visible while review.previewVisible.
Card {
    id: root
    visible: review.previewVisible
    readonly property var pv: review.preview

    // Editing the message or its snippets makes the preview out of date:
    // it closes, and the Review tab shows the last send again.
    Connections {
        target: composer
        function onTextChanged() { review.hidePreview() }
    }
    Connections {
        target: composer.attachments
        function onCountChanged() { review.hidePreview() }
    }

    function canSendNow() { return typeof composer.sendReviewed === "function" }

    function placeText(place) {
        const key = place.count === 1 ? "preview.leakLine" : "preview.leakLines"
        const lines = place.more > 0
            ? I18n.tr("preview.leakMoreLines", { lines: place.lines, more: place.more })
            : place.lines
        return I18n.tr(key, { segment: I18n.tr(place.titleKey), lines: lines })
    }

    function leakText(leak) {
        let places = []
        for (let i = 0; i < leak.places.length; i++) places.push(root.placeText(leak.places[i]))
        return I18n.tr("preview.leakItem", {
            value: leak.value,
            kind: I18n.tr(leak.kindKey),
            places: places.length > 0 ? places.join("; ") : I18n.tr("preview.leakNotFound")
        })
    }

    Text {
        text: I18n.tr("preview.title")
        font.family: Theme.sans
        font.pixelSize: 14
        font.weight: Font.DemiBold
        color: Theme.text
    }
    Text {
        Layout.fillWidth: true
        text: I18n.tr("preview.note")
        wrapMode: Text.Wrap
        font.family: Theme.sans
        font.pixelSize: Theme.fontSmall
        color: Theme.subtle
    }
    ErrorText {
        Layout.fillWidth: true
        error: root.pv.error ? root.pv.error : null
        wrapKey: root.pv.blocking ? "preview.blocking" : ""
    }
    CheckBox {
        id: risk
        visible: !!root.pv.hasErrors && !root.pv.blocking
        text: I18n.tr("common.understandRisk")
        checked: review.riskAccepted
        onToggled: review.setRiskAccepted(checked)
        contentItem: Text {
            leftPadding: risk.indicator.width + 8
            text: risk.text
            verticalAlignment: Text.AlignVCenter
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            color: Theme.text
        }
        indicator: Rectangle {
            implicitWidth: 16
            implicitHeight: 16
            y: (risk.height - height) / 2
            x: 2
            radius: 3
            color: risk.checked ? Theme.accent : Theme.panel
            border.color: risk.activeFocus ? Theme.accent : Theme.border
            Text {
                anchors.centerIn: parent
                visible: risk.checked
                text: "\u2713"
                color: Theme.textOnAccent
                font.pixelSize: 12
            }
        }
    }

    Text {
        visible: (root.pv.leaks || []).length > 0
        Layout.fillWidth: true
        text: I18n.tr("preview.leaksTitle", { count: (root.pv.leaks || []).length })
        wrapMode: Text.Wrap
        font.family: Theme.sans
        font.pixelSize: Theme.fontBody
        font.weight: Font.DemiBold
        color: Theme.error
    }
    Text {
        visible: (root.pv.leaks || []).length > 0
        Layout.fillWidth: true
        text: I18n.tr("preview.leaksNote")
        wrapMode: Text.Wrap
        font.family: Theme.sans
        font.pixelSize: Theme.fontSmall
        color: Theme.subtle
    }
    Repeater {
        model: root.pv.leaks || []
        TextEdit {
            required property var modelData
            Layout.fillWidth: true
            readOnly: true
            selectByMouse: true
            text: "\u2022 " + root.leakText(modelData)
            wrapMode: TextEdit.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            color: Theme.text
            selectionColor: Theme.accent
            selectedTextColor: Theme.textOnAccent
        }
    }

    Text {
        text: I18n.tr("preview.finalText")
        font.family: Theme.sans
        font.pixelSize: Theme.fontBody
        font.weight: Font.DemiBold
        color: Theme.text
    }
    PromptSegments {
        Layout.fillWidth: true
        segments: root.pv.segments || []
    }

    Text {
        text: I18n.tr("preview.review")
        font.family: Theme.sans
        font.pixelSize: Theme.fontBody
        font.weight: Font.DemiBold
        color: Theme.text
    }
    ReviewView {
        Layout.fillWidth: true
        report: root.pv.report ? root.pv.report : null
    }

    Flow {
        Layout.fillWidth: true
        spacing: 8
        AccentButton {
            id: copyButton
            property bool copied: false
            outlined: true
            text: I18n.tr(copied ? "common.copied" : "preview.copyText")
            onClicked: { review.copyText(); copied = true; copiedTimer.restart() }
            Timer { id: copiedTimer; interval: 1500; onTriggered: copyButton.copied = false }
        }
        AccentButton {
            objectName: "previewSend"
            text: I18n.tr(composer.reviewGate.always ? "compose.confirmSend" : "compose.send")
            enabled: review.canSend && root.canSendNow()
            onClicked: composer.sendReviewed(review.riskAccepted)
        }
    }

    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }
    ReviewGateRow { Layout.fillWidth: true }
}
