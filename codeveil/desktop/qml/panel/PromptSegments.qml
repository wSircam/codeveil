import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// The parts of a request as boxes (header, previous messages, message):
// used by the send preview and by the last send in the Review tab, so both
// look the same. `segments` are {key, titleKey, text, open, chars, parts}.
ColumnLayout {
    id: root
    spacing: 8
    property var segments: []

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

    Repeater {
        model: root.segments || []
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
}
