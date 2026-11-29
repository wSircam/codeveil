import QtQuick
import QtQuick.Layouts
import "../theme"

// A review report (shaped by bridge/review.py shape_review); null means
// "no send yet".
ColumnLayout {
    id: root
    property var report: null
    spacing: 6

    function itemText(item) {
        return item.key !== "" ? I18n.tr(item.key, item.params) : item.text
    }

    Text {
        visible: !root.report
        Layout.fillWidth: true
        text: I18n.tr("review.noSend")
        wrapMode: Text.Wrap
        font.family: Theme.sans
        font.pixelSize: Theme.fontBody
        color: Theme.subtle
    }

    Repeater {
        model: root.report ? root.report.errors : []
        Text {
            required property var modelData
            Layout.fillWidth: true
            text: "\u2022 " + root.itemText(modelData)
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontBody
            color: Theme.error
        }
    }

    Text {
        visible: !!root.report && root.report.aliasList !== ""
        Layout.fillWidth: true
        text: root.report ? I18n.tr("review.aliases", { list: root.report.aliasList }) : ""
        wrapMode: Text.Wrap
        font.family: Theme.sans
        font.pixelSize: Theme.fontBody
        color: Theme.text
    }
    Text {
        visible: !!root.report
        Layout.fillWidth: true
        text: root.report ? I18n.tr("review.strings", {
            total: root.report.stringsTotal, interpolated: root.report.stringsInterpolated }) : ""
        wrapMode: Text.Wrap
        font.family: Theme.sans
        font.pixelSize: Theme.fontBody
        color: Theme.text
    }

    Repeater {
        model: root.report ? root.report.lists : []
        Collapsible {
            id: section
            required property var modelData
            Layout.fillWidth: true
            title: I18n.tr(modelData.titleKey) + " (" + modelData.count + ")"
            Repeater {
                model: section.modelData.items
                Text {
                    required property var modelData
                    Layout.fillWidth: true
                    text: "\u2022 " + root.itemText(modelData)
                    wrapMode: Text.Wrap
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontSmall
                    color: Theme.text
                }
            }
        }
    }

    Collapsible {
        visible: !!root.report
        Layout.fillWidth: true
        title: I18n.tr("review.kept")
        Repeater {
            model: root.report ? root.report.kept : []
            Text {
                required property var modelData
                Layout.fillWidth: true
                text: modelData.category + ": " + (modelData.text !== "" ? modelData.text : I18n.tr("common.none"))
                wrapMode: Text.Wrap
                font.family: Theme.sans
                font.pixelSize: Theme.fontSmall
                color: Theme.text
            }
        }
    }
}
