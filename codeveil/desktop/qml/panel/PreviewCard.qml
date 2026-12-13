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

    // The scrolling ancestor of `item` (the panel), or null.
    function outerFlickable(item) {
        for (let p = item.parent; p; p = p.parent) {
            if (p.contentY !== undefined && p.flicking !== undefined) return p
        }
        return null
    }
    // Wheel over a nested text box: it scrolls first, the panel gets the rest.
    function wheelNested(flick, event) {
        const step = event.pixelDelta.y !== 0 ? event.pixelDelta.y : event.angleDelta.y / 120 * 48
        const innerMax = Math.max(0, flick.contentHeight - flick.height)
        const wanted = flick.contentY - step
        const inner = Math.max(0, Math.min(innerMax, wanted))
        let rest = wanted - inner
        flick.contentY = inner
        const outer = root.outerFlickable(flick)
        if (outer && rest !== 0) {
            const outerMax = Math.max(0, outer.contentHeight - outer.height)
            outer.contentY = Math.max(0, Math.min(outerMax, outer.contentY + rest))
        }
        event.accepted = true
    }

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
            boxed: true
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
                    // Nested in the panel's scroll: dragging belongs to the
                    // panel, and the wheel scrolls this text until it reaches
                    // an end, then hands the rest to the panel (no fight).
                    interactive: false
                    ScrollBar.vertical: AppScrollBar {}
                    WheelHandler {
                        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                        onWheel: (event) => root.wheelNested(segFlick, event)
                    }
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
        AccentButton {
            outlined: true
            text: I18n.tr("preview.backToEdit")
            onClicked: review.hidePreview()
        }
    }

    Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }
    ReviewGateRow { Layout.fillWidth: true }
}
