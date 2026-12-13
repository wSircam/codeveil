import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../theme"
import "../../components"

// Usage section: every token spent per model and in total, from the usage
// log (deleted, edited or forked chats still count).
Popup {
    id: dlg
    objectName: "usageDialog"
    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    width: Math.min(640, (parent ? parent.width : 700) - 80)
    padding: 20
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    property var usage: null
    property var error: null
    // "model", "day" or "month": what each row of the table is.
    property string mode: "model"
    readonly property var shownRows: !usage ? []
        : (mode === "day" ? usage.days : (mode === "month" ? usage.months : usage.rows))
    readonly property bool loading: usage === null && error === null

    onAboutToShow: { usage = null; error = null; chats.loadUsage() }

    Connections {
        target: chats
        function onUsageLoaded(view) { dlg.usage = view }
        function onActionFailed(action, err) { if (action === "usage") dlg.error = err }
    }

    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; easing.type: Theme.ease; duration: Theme.animMs } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; easing.type: Theme.easeExit; duration: Theme.fastMs } }
    Overlay.modal: Rectangle { color: Theme.dark ? "#a6000000" : "#66000000" }
    background: Rectangle { radius: Theme.radiusLarge; color: Theme.panel; border.color: Theme.borderStrong }

    contentItem: ColumnLayout {
        spacing: 12
        RowLayout {
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                text: I18n.tr("usage.title")
                font.family: Theme.sans
                font.pixelSize: 16
                font.weight: Font.DemiBold
                color: Theme.text
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            IconButton { iconName: "close"; tip: I18n.tr("common.close"); onClicked: dlg.close() }
        }
        Text {
            Layout.fillWidth: true
            text: dlg.usage && dlg.usage.since !== ""
                  ? I18n.tr("usage.introSince", { date: dlg.usage.since }) : I18n.tr("usage.intro")
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }
        LoadingLabel { visible: dlg.loading; text: I18n.tr("common.loading") }
        ErrorText { Layout.fillWidth: true; error: dlg.error }

        // Totals.
        Card {
            Layout.fillWidth: true
            visible: !!dlg.usage
            RowLayout {
                Layout.fillWidth: true
                spacing: 18
                Repeater {
                    model: [["tokens.input", "input"], ["tokens.output", "output"],
                            ["tokens.total", "total"], ["usage.calls", "calls"]]
                    delegate: ColumnLayout {
                        required property var modelData
                        spacing: 2
                        Text {
                            text: I18n.tr(modelData[0])
                            font.family: Theme.sans
                            font.pixelSize: Theme.fontSmall
                            color: Theme.subtle
                        }
                        Text {
                            objectName: "usageTotal_" + modelData[1]
                            text: dlg.usage ? String(dlg.usage.total[modelData[1]]) : ""
                            font.family: Theme.mono
                            font.pixelSize: 16
                            font.weight: Font.DemiBold
                            color: Theme.text
                        }
                    }
                }
                Item { Layout.fillWidth: true }
            }
        }

        Segmented {
            objectName: "usageMode"
            visible: !!dlg.usage && dlg.usage.rows.length > 0
            current: dlg.mode
            options: [{ value: "model", label: I18n.tr("usage.byModel") },
                      { value: "day", label: I18n.tr("usage.byDay") },
                      { value: "month", label: I18n.tr("usage.byMonth") }]
            onPicked: (value) => dlg.mode = value
        }

        Text {
            visible: !!dlg.usage && dlg.usage.rows.length === 0
            text: I18n.tr("usage.empty")
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }

        // One row per model (biggest first) or per day / month (newest
        // first), with a bar against the biggest row. Scrolls when long.
        Flickable {
            id: tableScroll
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(grid.implicitHeight,
                                             Math.max(200, (dlg.parent ? dlg.parent.height : 700) - 360))
            visible: !!dlg.usage && dlg.usage.rows.length > 0
            contentWidth: width
            contentHeight: grid.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: AppScrollBar {}
        GridLayout {
            id: grid
            width: tableScroll.width - 12
            columns: 5
            columnSpacing: 12
            rowSpacing: 8
            Repeater {
                model: [dlg.mode === "day" ? "usage.day" : (dlg.mode === "month" ? "usage.month" : "usage.model"),
                        "tokens.input", "tokens.output", "tokens.total", "usage.calls"]
                delegate: Text {
                    required property string modelData
                    required property int index
                    Layout.fillWidth: index === 0
                    Layout.alignment: index === 0 ? Qt.AlignLeft : Qt.AlignRight
                    text: I18n.tr(modelData)
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontSmall
                    font.weight: Font.DemiBold
                    color: Theme.subtle
                }
            }
            Repeater {
                model: dlg.shownRows
                delegate: ColumnLayout {
                    required property var modelData
                    Layout.row: 1 + index
                    Layout.column: 0
                    Layout.fillWidth: true
                    required property int index
                    spacing: 3
                    Text {
                        Layout.fillWidth: true
                        text: modelData.name
                        elide: Text.ElideMiddle
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontSmall
                        color: Theme.text
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: 4
                        radius: 2
                        color: Theme.sunken
                        Rectangle {
                            height: parent.height
                            radius: 2
                            width: Math.max(4, parent.width * modelData.share)
                            color: Theme.accent
                        }
                    }
                }
            }
            Repeater {
                model: dlg.shownRows
                delegate: Text {
                    required property var modelData
                    required property int index
                    Layout.row: 1 + index; Layout.column: 1; Layout.alignment: Qt.AlignRight
                    text: modelData.input
                    font.family: Theme.mono; font.pixelSize: Theme.fontSmall; color: Theme.text
                }
            }
            Repeater {
                model: dlg.shownRows
                delegate: Text {
                    required property var modelData
                    required property int index
                    Layout.row: 1 + index; Layout.column: 2; Layout.alignment: Qt.AlignRight
                    text: modelData.output
                    font.family: Theme.mono; font.pixelSize: Theme.fontSmall; color: Theme.text
                }
            }
            Repeater {
                model: dlg.shownRows
                delegate: Text {
                    required property var modelData
                    required property int index
                    Layout.row: 1 + index; Layout.column: 3; Layout.alignment: Qt.AlignRight
                    text: modelData.total
                    font.family: Theme.mono; font.pixelSize: Theme.fontSmall; color: Theme.text
                }
            }
            Repeater {
                model: dlg.shownRows
                delegate: Text {
                    required property var modelData
                    required property int index
                    Layout.row: 1 + index; Layout.column: 4; Layout.alignment: Qt.AlignRight
                    text: String(modelData.calls)
                    font.family: Theme.mono; font.pixelSize: Theme.fontSmall; color: Theme.text
                }
            }
        }
        }
    }
}
