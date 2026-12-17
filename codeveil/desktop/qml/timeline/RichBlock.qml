import QtQuick
import "../theme"

// Markdown text of a response. `html` is ALWAYS the output of
// codeveil.rendering.markdown.to_rich_text (escaped subset, no images); only
// the fixed style sheet below is added here (".path" tints the names of the
// files the chat sent). Links open only on click and
// only after the bridge's safe_href check.
TextEdit {
    id: root
    property string html: ""

    readonly property string css:
        "a { color: " + Theme.accent + "; }"
        + " tt { font-family: '" + Theme.mono + "'; background-color: " + Theme.sunken + "; }"
        + " blockquote { color: " + Theme.subtle + "; }"
        + " .path { color: " + Theme.pathTint + "; }"
        + " h3 { font-size: 18px; } h4 { font-size: 16px; } h5 { font-size: 14px; }"
        + " p, li { line-height: 140%; }"

    text: "<html><head><style>" + css + "</style></head><body>" + html + "</body></html>"
    textFormat: TextEdit.RichText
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

    onLinkActivated: function(link) {
        if (timeline.safeHref(link))
            Qt.openUrlExternally(link)
    }

    HoverHandler {
        cursorShape: root.hoveredLink !== "" ? Qt.PointingHandCursor : Qt.IBeamCursor
    }
}
