import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// One file in a list of the right panel (Files tab "Already sent", Review
// tab): the real name on top with its version and eye in fixed columns,
// and under it the M / A / D letter of a pull request file (or a badge)
// and the folder, or a detail line. Red with a leak badge when it holds leaks. A click opens
// the file (`opened`), the eye how it travels (`eyeClicked`).
Rectangle {
    id: root
    property string path: ""            // "folder/name" or "name"
    property string shownName: ""       // overrides the name (Before / After rows)
    property string badge: ""
    property string status: ""          // "M" | "A" | "D": a pull request file's letter
    property string detail: ""          // second line after the badge (else the folder)
    property string version: ""
    property int leaks: 0
    property bool indented: false
    property string tip: ""
    property string eyeTip: ""
    signal opened()
    signal eyeClicked()

    readonly property int cut: path.lastIndexOf("/")
    readonly property string fileName: shownName !== "" ? shownName : (cut >= 0 ? path.slice(cut + 1) : path)
    readonly property string folder: shownName !== "" || cut < 0 ? "" : path.slice(0, cut)
    readonly property string second: detail !== "" ? detail : folder
    readonly property bool twoLines: badge !== "" || status !== "" || second !== ""
    readonly property bool leaky: leaks > 0

    implicitHeight: twoLines ? 44 : 30
    radius: Theme.radius
    color: hover.hovered ? Theme.cardHover : "transparent"
    border.width: activeFocus || leaky ? 2 : 0
    border.color: activeFocus ? Theme.focusRing : Theme.error
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: [root.fileName, root.badge, letter.word, root.second, root.version,
                      root.leaky ? I18n.tr("preview.leakBadge", { count: root.leaks }) : ""]
                     .filter(t => t !== "").join(", ")
    Accessible.description: root.tip
    Accessible.onPressAction: root.opened()
    Keys.onReturnPressed: root.opened()
    Keys.onEnterPressed: root.opened()
    Keys.onSpacePressed: root.opened()
    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
    TapHandler { onTapped: root.opened() }
    ToolTip.visible: hover.hovered && root.tip !== ""
    ToolTip.text: root.folder !== "" ? root.path + "\n" + root.tip : root.tip
    ToolTip.delay: 600

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: root.indented ? 30 : 8
        anchors.rightMargin: 6
        spacing: 6
        Icon {
            visible: !root.indented
            Layout.alignment: root.twoLines ? Qt.AlignTop : Qt.AlignVCenter
            Layout.topMargin: root.twoLines ? 7 : 0
            name: "file"
            size: 13
            color: root.leaky ? Theme.error : Theme.subtle
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            Text {
                Layout.fillWidth: true
                text: root.fileName
                textFormat: Text.PlainText
                elide: Text.ElideMiddle
                font.family: root.indented ? Theme.sans : Theme.mono
                font.pixelSize: Theme.fontSmall
                font.weight: root.indented ? Font.Normal : Font.DemiBold
                color: root.leaky ? Theme.error : Theme.text
            }
            RowLayout {
                visible: root.twoLines
                Layout.fillWidth: true
                spacing: 6
                StatusLetter {
                    id: letter
                    status: root.status
                }
                Badge {
                    visible: root.badge !== ""
                    text: root.badge
                }
                Text {
                    Layout.fillWidth: true
                    visible: root.second !== ""
                    text: root.second
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    font.family: Theme.sans
                    font.pixelSize: 11
                    color: Theme.subtle
                }
            }
        }
        // "2 leaks", red, as the boxes show it.
        Rectangle {
            objectName: "fileRowLeaks"
            visible: root.leaky
            Layout.alignment: root.twoLines ? Qt.AlignTop : Qt.AlignVCenter
            Layout.topMargin: root.twoLines ? 5 : 0
            implicitWidth: leakText.implicitWidth + 12
            implicitHeight: leakText.implicitHeight + 4
            radius: height / 2
            color: Theme.error
            Text {
                id: leakText
                anchors.centerIn: parent
                text: I18n.tr("preview.leakBadge", { count: root.leaks })
                font.family: Theme.sans
                font.pixelSize: 11
                font.weight: Font.DemiBold
                color: Theme.textOnAccent
            }
        }
        Text {
            Layout.alignment: root.twoLines ? Qt.AlignTop : Qt.AlignVCenter
            Layout.topMargin: root.twoLines ? 6 : 0
            Layout.preferredWidth: 22
            horizontalAlignment: Text.AlignRight
            text: root.version
            font.family: Theme.sans
            font.pixelSize: 11
            color: Theme.subtle
        }
        IconButton {
            objectName: "fileRowEye"
            Layout.alignment: root.twoLines ? Qt.AlignTop : Qt.AlignVCenter
            Layout.topMargin: root.twoLines ? 1 : 0
            implicitWidth: 24
            implicitHeight: 24
            iconSize: 13
            iconName: "eye"
            tip: root.eyeTip
            Accessible.name: tip
            onClicked: root.eyeClicked()
        }
    }
}
