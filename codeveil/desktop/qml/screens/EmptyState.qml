import QtQuick
import QtQuick.Layouts
import "../theme"
import "../components"

// Shown when something is missing to write (startup.needsSetup): the title,
// detail and button come from the startup diagnosis. When everything is ready
// and the draft is empty, it shows the three-step guide instead.
Item {
    objectName: "emptyState"
    readonly property var d: startup.diagnosis
    readonly property bool ready: d.ready
    readonly property string titleText: ready ? I18n.tr("startup.guideTitle")
                                              : I18n.tr(d.title.key, d.title.params)

    function focusButton() { actionButton.forceActiveFocus() }

    // Screen readers hear what is missing when this appears or changes.
    Accessible.role: Accessible.Pane
    Accessible.name: titleText
    onTitleTextChanged: if (!ready) announce()
    Component.onCompleted: if (!ready) announce()
    function announce() {
        Accessible.announce(titleText + ". " + I18n.tr(d.detail.key, d.detail.params),
                            Accessible.Assertive)
    }

    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(460, parent.width - 48)
        spacing: 10

        Rectangle {
            Layout.alignment: Qt.AlignHCenter
            width: 52; height: 52; radius: 26
            color: Theme.accentSoft
            Icon { anchors.centerIn: parent; name: "key"; size: 24; color: Theme.accent }
        }
        Text {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            text: titleText
            Accessible.role: Accessible.Heading
            Accessible.name: text
            font.family: Theme.sans
            font.pixelSize: 18
            font.weight: Font.DemiBold
            color: Theme.text
        }
        Text {
            Layout.fillWidth: true
            visible: !ready
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            text: ready ? "" : I18n.tr(d.detail.key, d.detail.params)
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            color: Theme.subtle
        }
        AccentButton {
            id: actionButton
            objectName: "startup-action-button"
            focusPolicy: Qt.StrongFocus
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 6
            visible: !ready
            text: ready ? "" : I18n.tr(d.button.key, d.button.params)
            onClicked: startup.openSettings()
        }
        Repeater {
            model: ready && startup.showGuide ? startup.guideSteps : []
            Text {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: (index + 1) + ". " + I18n.tr(modelData)
                font.family: Theme.sans
                font.pixelSize: Theme.fontBody
                color: Theme.subtle
            }
        }
    }
}
