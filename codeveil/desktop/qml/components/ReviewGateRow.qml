import QtQuick
import QtQuick.Layouts
import "../theme"

// "Always review before sending" (composer.reviewGate, app-wide, also in
// Settings > Privacy): on and locked for the first sends that obfuscate
// something, with a note of how many remain; then it can be turned off and
// on again at any time.
ColumnLayout {
    id: root
    spacing: 4

    RowLayout {
        Layout.fillWidth: true
        spacing: 10
        AppSwitch {
            id: gateSwitch
            objectName: "alwaysReviewSwitch"
            checked: composer.reviewGate.always
            enabled: !composer.reviewGate.locked
            Accessible.name: I18n.tr("review.alwaysReview")
            onToggled: composer.setAlwaysReview(checked)
        }
        Text {
            Layout.fillWidth: true
            text: I18n.tr("review.alwaysReview")
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            color: Theme.text
            TapHandler {
                enabled: gateSwitch.enabled
                onTapped: composer.setAlwaysReview(!gateSwitch.checked)
            }
        }
    }
    Text {
        Layout.fillWidth: true
        objectName: "alwaysReviewNote"
        text: composer.reviewGate.locked
              ? I18n.tr("review.gateLocked", { count: composer.reviewGate.remaining,
                                               required: composer.reviewGate.required })
              : I18n.tr(composer.reviewGate.always ? "review.gateFree" : "review.gateOff")
        wrapMode: Text.Wrap
        font.family: Theme.sans
        font.pixelSize: Theme.fontSmall
        color: Theme.subtle
    }
}
