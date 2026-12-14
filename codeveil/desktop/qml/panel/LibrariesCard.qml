import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Libraries of the open chat (Files tab of the Context panel): the library
// packs whose public names stay readable. A pack turns on when a file of
// the chat imports it; the switch turns it off (its names are veiled
// again) or turns on one the code never imported. The rows come from
// composer.libraries (ui_logic.libraries.panel_rows).
Card {
    id: root
    objectName: "contextLibraries"

    readonly property var rows: composer.libraries || []
    // The bridge fixes each row's group when the chat or the files to send
    // change: flipping a switch never moves a row (no jump, no animation).
    readonly property var activeRows: rows.filter(row => row.group === "main")
    readonly property var otherRows: rows.filter(row => row.group === "other")

    Text {
        Layout.fillWidth: true
        text: I18n.tr("libraries.title", { count: root.rows.filter(row => row.active).length })
        font.family: Theme.sans
        font.pixelSize: 14
        font.weight: Font.DemiBold
        color: Theme.text
        Accessible.role: Accessible.Heading
        Accessible.name: text
    }
    Text {
        Layout.fillWidth: true
        visible: root.activeRows.length === 0
        text: I18n.tr("libraries.none")
        wrapMode: Text.Wrap
        font.family: Theme.sans
        font.pixelSize: Theme.fontSmall
        color: Theme.subtle
    }

    Repeater {
        model: root.activeRows
        delegate: LibraryRow {
            required property var modelData
            required property int index
            Layout.fillWidth: true
            row: modelData
            first: index === 0
        }
    }

    Collapsible {
        Layout.fillWidth: true
        objectName: "contextLibrariesOther"
        title: I18n.tr("libraries.other", { count: root.otherRows.length })
        visible: root.otherRows.length > 0

        Text {
            Layout.fillWidth: true
            Layout.bottomMargin: 4
            text: I18n.tr("libraries.manualWarning")
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.subtle
        }
        Repeater {
            model: root.otherRows
            delegate: LibraryRow {
                required property var modelData
                required property int index
                Layout.fillWidth: true
                row: modelData
                first: index === 0
            }
        }
    }

    // One library: name, state and switch, with a line above it (except
    // the first of its list) and room around it, so each switch reads as
    // part of its own row from a distance.
    component LibraryRow: ColumnLayout {
        id: entry
        property var row: ({})
        property bool first: false
        spacing: 0

        Rectangle {
            Layout.fillWidth: true
            Layout.bottomMargin: 8
            implicitHeight: 1
            visible: !entry.first
            color: Theme.border
        }
        RowLayout {
            Layout.bottomMargin: (entry.row.conflicts || []).length > 0 ? 2 : 8
            Layout.fillWidth: true
            spacing: 8
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0
                Text {
                    Layout.fillWidth: true
                    text: entry.row.name
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    font.family: Theme.sans
                    font.pixelSize: Theme.fontBody
                    color: entry.row.active ? Theme.text : Theme.subtle
                }
                Text {
                    Layout.fillWidth: true
                    text: I18n.tr("libraries.state." + entry.row.state)
                    elide: Text.ElideRight
                    font.family: Theme.sans
                    font.pixelSize: 11
                    color: Theme.subtle
                }
            }
            AppSwitch {
                objectName: "librarySwitch-" + entry.row.id
                checked: entry.row.active
                enabled: composer.librariesEnabled
                Accessible.name: I18n.tr("libraries.switchLabel", { name: entry.row.name })
                ToolTip.visible: hovered
                ToolTip.delay: 600
                ToolTip.text: entry.row.active ? I18n.tr("libraries.turnOff")
                                               : I18n.tr("libraries.turnOn")
                onToggled: composer.setLibrary(entry.row.id, checked)
            }
        }
        // A name of the library that the user's code also declares: while
        // the library is on, that name of the user stays readable.
        Text {
            Layout.fillWidth: true
            Layout.bottomMargin: 8
            visible: (entry.row.conflicts || []).length > 0
            text: I18n.tr(entry.row.active ? "libraries.conflictOn" : "libraries.conflictOff",
                          { names: (entry.row.conflicts || []).join(", ") })
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: 11
            color: entry.row.active ? Theme.error : Theme.subtle
        }
    }
}
