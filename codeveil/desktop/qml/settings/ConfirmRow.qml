import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Inline confirmation ("Remove X? Yes, remove / No"). Esc or "No" close it.
Rectangle {
    id: root
    property string text: ""
    property string ident: ""
    signal confirmed()
    signal dismissed()

    function show() {
        visible = true
        yes.forceActiveFocus()
    }

    visible: false
    Layout.fillWidth: true
    implicitHeight: flow.implicitHeight + 16
    radius: Theme.radius
    color: Theme.accentSoft
    border.color: Theme.border
    Accessible.role: Accessible.Grouping
    Accessible.name: root.text

    Flow {
        id: flow
        x: 10
        y: 8
        width: parent.width - 20
        spacing: 8
        Text {
            width: Math.max(160, flow.width - yes.width - no.width - 2 * flow.spacing)
            height: yes.height
            verticalAlignment: Text.AlignVCenter
            wrapMode: Text.Wrap
            text: root.text
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            color: Theme.text
        }
        DangerButton {
            id: yes
            objectName: "confirm-yes-" + root.ident
            text: I18n.tr("settings.confirmRemove")
            onClicked: { root.visible = false; root.confirmed() }
        }
        AccentButton {
            id: no
            outlined: true
            text: I18n.tr("common.no")
            onClicked: { root.visible = false; root.dismissed() }
        }
    }
    Keys.onEscapePressed: (event) => { root.visible = false; root.dismissed(); event.accepted = true }
}
