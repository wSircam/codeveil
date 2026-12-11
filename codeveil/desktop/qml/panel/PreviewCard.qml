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

    function canSendNow() { return typeof composer.sendReviewed === "function" }

    function escapeHtml(text) {
        return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    }

    // Segment text with its leaks highlighted (parts from the bridge).
    function highlighted(parts) {
        let html = ""
        for (let i = 0; i < parts.length; i++) {
            const piece = escapeHtml(parts[i].text)
            html += parts[i].leak
                ? "<span style=\"background-color:" + Theme.leakBg + ";\"><b>" + piece + "</b></span>"
                : piece
        }
        return "<div style=\"white-space:pre-wrap;\">" + html + "</div>"
    }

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
    Repeater {
        model: root.pv.segments || []
        Collapsible {
            id: seg
            required property var modelData
            Layout.fillWidth: true
            mono: true
            open: modelData.open
            title: "<" + I18n.tr(modelData.titleKey) + ">"
            meta: I18n.tr("preview.chars", { chars: Number(modelData.chars).toLocaleString(Qt.locale("en_US"), "f", 0) })
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(segFlick.contentHeight + 16, 280)
                color: Theme.sunken
                radius: Theme.radius
                Flickable {
                    id: segFlick
                    anchors.fill: parent
                    anchors.margins: 8
                    clip: true
                    contentWidth: width
                    contentHeight: segText.implicitHeight
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: AppScrollBar {}
                    TextEdit {
                        id: segText
                        width: segFlick.width
                        readOnly: true
                        selectByMouse: true
                        textFormat: seg.modelData.parts.length > 0 ? TextEdit.RichText : TextEdit.PlainText
                        text: seg.modelData.parts.length > 0
                            ? root.highlighted(seg.modelData.parts) : seg.modelData.text
                        wrapMode: TextEdit.Wrap
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontSmall
                        color: Theme.text
                        selectionColor: Theme.accent
                        selectedTextColor: Theme.textOnAccent
                    }
                }
            }
        }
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

    Text {
        text: I18n.tr("preview.termsTitle")
        font.family: Theme.sans
        font.pixelSize: Theme.fontBody
        font.weight: Font.DemiBold
        color: Theme.text
    }
    Text {
        text: I18n.tr("preview.termsLabel")
        font.family: Theme.sans
        font.pixelSize: Theme.fontSmall
        color: Theme.subtle
    }
    TextArea {
        id: terms
        Layout.fillWidth: true
        Layout.preferredHeight: 84
        text: review.termsText
        onTextChanged: if (text !== review.termsText) review.setTermsText(text)
        wrapMode: TextEdit.Wrap
        selectByMouse: true
        font.family: Theme.mono
        font.pixelSize: Theme.fontBody
        color: Theme.text
        selectionColor: Theme.accent
        selectedTextColor: Theme.textOnAccent
        leftPadding: 10
        rightPadding: 10
        topPadding: 6
        bottomPadding: 6
        background: Rectangle {
            radius: Theme.radius
            color: Theme.panel
            border.width: terms.activeFocus ? 2 : 1
            border.color: terms.activeFocus ? Theme.accent : Theme.border
        }
    }
    Repeater {
        model: review.matches
        Text {
            required property var modelData
            Layout.fillWidth: true
            text: I18n.tr("preview.match", { term: modelData.term, context: modelData.context })
            wrapMode: Text.Wrap
            font.family: Theme.mono
            font.pixelSize: Theme.fontSmall
            color: Theme.text
        }
    }
    Text {
        visible: review.matches.length === 0
        text: I18n.tr("preview.noMatches")
        font.family: Theme.sans
        font.pixelSize: Theme.fontSmall
        color: Theme.subtle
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
            text: I18n.tr("compose.send")
            enabled: review.canSend && root.canSendNow()
            onClicked: composer.sendReviewed(review.riskAccepted, review.terms())
        }
        AccentButton {
            outlined: true
            text: I18n.tr("preview.backToEdit")
            onClicked: review.hidePreview()
        }
    }
}
