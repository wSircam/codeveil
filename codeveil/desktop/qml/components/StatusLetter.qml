import QtQuick
import QtQuick.Controls
import "../theme"

// A pull request file's status as one letter, like GitHub or VS Code:
// M modified (amber), A added (green), D deleted (red). Screen only: it
// never travels to the AI. The word shows as a tooltip and to screen readers.
Rectangle {
    id: root
    property string status: ""          // "M" | "A" | "D"
    readonly property string word: root.status === "M" ? I18n.tr("context.sideChanged")
        : root.status === "A" ? I18n.tr("context.sideAdded")
        : root.status === "D" ? I18n.tr("context.sideRemoved") : ""
    readonly property color tone: root.status === "M" ? (Theme.dark ? "#e3b341" : "#9a6700")
        : root.status === "A" ? (Theme.dark ? "#56d364" : "#1a7f37")
        : (Theme.dark ? "#f85149" : "#cf222e")

    visible: root.status !== ""
    implicitWidth: 16
    implicitHeight: 16
    radius: 3
    color: Qt.rgba(root.tone.r, root.tone.g, root.tone.b, Theme.dark ? 0.18 : 0.12)
    border.width: 1
    border.color: Qt.rgba(root.tone.r, root.tone.g, root.tone.b, 0.55)
    Accessible.role: Accessible.StaticText
    Accessible.name: root.word

    Text {
        anchors.centerIn: parent
        text: root.status
        font.family: Theme.mono
        font.pixelSize: 11
        font.weight: Font.Bold
        color: root.tone
    }
    HoverHandler { id: hover }
    ToolTip.visible: hover.hovered && root.word !== ""
    ToolTip.text: root.word
    ToolTip.delay: 400
}
