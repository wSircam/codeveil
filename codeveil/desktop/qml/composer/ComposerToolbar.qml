import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Toolbar. Narrow box: the model combo shrinks (short name,
// then elided) so everything stays on one row; only when even
// the smallest combo does not fit do the combos move to their
// own row above the buttons.
GridLayout {
    id: toolbar
    objectName: "composerToolbar"
    // Width the toolbar lays out in (the inside of the message box).
    property real availableWidth: width
    // Something to review or send (the eye and Send need it).
    property bool hasSomething: false
    // The + menu: the host opens its dialogs.
    signal attachFiles()
    signal attachFolder()
    signal newSnippet()
    signal attachImages()
    // Width the row needs with full or short combos (fixed
    // parts + the tokens button, whose text varies), plus a
    // little free space: below it the layout steps down.
    readonly property real fixedWidth: 34 + tokensButton.fullWidth + 30 + 34
                                       + columnSpacing * 6 + 24
    // Combos sized to their content: the model gets more room
    // (capped, then elided) than the reasoning effort.
    readonly property real modelFull: Math.min(240, Math.max(120,
        modelCombo.fitFor(composer.modelOptions.map(o => o.label))))
    readonly property real modelShort: Math.min(170, Math.max(100,
        modelCombo.fitFor(composer.modelOptions.map(o => o.short))))
    readonly property real reasoningWidth: Math.max(80,
        reasoningCombo.fitFor(composer.reasoningOptions.map(m => Msg.tr(m))))
    // Smallest model combo before the combos leave the row:
    // below the short name it elides with "...".
    readonly property real modelMin: 96
    // Room left for the model combo on the single row.
    readonly property real modelRoom: toolbar.availableWidth - fixedWidth - reasoningWidth - 8
    readonly property bool narrow: modelRoom < modelFull
    readonly property bool stacked: modelRoom < modelMin
    // A stacked row only holds the two combos: full names fit
    // more often there.
    readonly property bool tiny: stacked
        && toolbar.availableWidth < modelShort + reasoningWidth + columnSpacing
    readonly property real modelWidth: tiny ? toolbar.availableWidth
        : stacked ? Math.min(modelFull, toolbar.availableWidth - reasoningWidth - columnSpacing)
        : Math.min(modelFull, modelRoom)
    readonly property bool shortNames: modelWidth < modelFull
    Layout.fillWidth: true
    columns: 7
    columnSpacing: 6
    rowSpacing: 6

    IconButton {
        id: plusButton
        Layout.row: toolbar.stacked ? 1 : 0
        Layout.column: 0
        round: true
        iconName: "plus"
        tip: I18n.tr("attach.title")
        Accessible.name: I18n.tr("attach.label")
        enabled: composer.inputEnabled && !composer.scanning
        opacity: enabled ? 1 : 0.5
        onClicked: plusMenu.popup(plusButton, 0, -plusMenu.implicitHeight - 4)
        AppMenu {
            id: plusMenu
            AppMenuItem {
                text: I18n.tr("attach.files")
                onTriggered: toolbar.attachFiles()
            }
            AppMenuItem {
                text: I18n.tr("attach.folder")
                onTriggered: toolbar.attachFolder()
            }
            AppMenuItem {
                text: I18n.tr("attach.snippet")
                onTriggered: toolbar.newSnippet()
            }
            AppMenuItem {
                text: I18n.tr("attach.image")
                onTriggered: toolbar.attachImages()
            }
        }
    }

    // Model and reasoning effort, each sized to its content
    // (the model gets more room); on their own row when stacked.
    GridLayout {
        Layout.row: 0
        Layout.column: toolbar.stacked ? 0 : 1
        Layout.columnSpan: toolbar.stacked ? 7 : 2
        Layout.fillWidth: toolbar.tiny
        // Too narrow for both side by side: one above the other.
        columns: toolbar.tiny ? 1 : 2
        columnSpacing: toolbar.columnSpacing
        rowSpacing: toolbar.rowSpacing

        AppCombo {
            id: modelCombo
            objectName: "modelCombo"
            compact: true
            pill: true
            implicitWidth: toolbar.modelWidth
            model: composer.modelOptions.length > 0
                   ? composer.modelOptions.map(o => toolbar.shortNames ? o.short : o.label)
                   : [I18n.tr("model.none")]
            currentIndex: composer.modelOptions.length > 0 ? composer.modelIndex : 0
            enabled: composer.modelOptions.length > 0
            onActivated: (index) => composer.setModel(index)
            Accessible.name: I18n.tr("model.label")
            ToolTip.visible: hovered && !popup.visible
            ToolTip.text: I18n.tr("model.label")
            ToolTip.delay: 600
        }

        AppCombo {
            id: reasoningCombo
            objectName: "reasoningCombo"
            compact: true
            pill: true
            implicitWidth: toolbar.reasoningWidth
            Layout.fillWidth: toolbar.tiny
            model: composer.reasoningOptions.map(m => Msg.tr(m))
            currentIndex: composer.reasoningIndex
            enabled: composer.reasoningEnabled
            onActivated: (index) => composer.setReasoning(index)
            Accessible.name: I18n.tr("reasoning.label")
            ToolTip.visible: hovered && !popup.visible
            ToolTip.text: I18n.tr("reasoning.title")
            ToolTip.delay: 600
        }
    }

    Item {
        Layout.row: toolbar.stacked ? 1 : 0
        Layout.column: toolbar.stacked ? 1 : 3
        Layout.columnSpan: toolbar.stacked ? 3 : 1
        Layout.fillWidth: true
    }

    TokensButton {
        id: tokensButton
        Layout.row: toolbar.stacked ? 1 : 0
        Layout.column: 4
        // The button row of a very narrow box cannot hold the figures.
        iconOnly: toolbar.stacked && toolbar.availableWidth < toolbar.fixedWidth + 8
    }

    IconButton {
        Layout.row: toolbar.stacked ? 1 : 0
        Layout.column: 5
        iconName: "eye"
        tip: I18n.tr("compose.reviewTitle")
        Accessible.name: I18n.tr("compose.review")
        enabled: composer.canSend && toolbar.hasSomething
        opacity: enabled ? 1 : 0.5
        onClicked: composer.review()
    }

    // Round accent send button (direct send, no preview)
    AbstractButton {
        id: sendButton
        Layout.row: toolbar.stacked ? 1 : 0
        Layout.column: 6
        implicitWidth: 34
        implicitHeight: 34
        enabled: composer.canSend && toolbar.hasSomething
        hoverEnabled: true
        focusPolicy: Qt.TabFocus
        onClicked: composer.sendOrReview()
        Accessible.name: I18n.tr("compose.send")
        background: Rectangle {
            radius: width / 2
            color: sendButton.hovered && sendButton.enabled ? Theme.accentHover : Theme.accent
            opacity: sendButton.enabled ? 1 : 0.4
            Behavior on color { ColorAnimation { easing.type: Theme.ease; duration: Theme.hoverMs } }
        }
        contentItem: Item {
            Icon {
                anchors.centerIn: parent
                name: "arrowUp"
                size: 16
                color: Theme.textOnAccent
            }
        }
        ToolTip.visible: hovered
        ToolTip.text: I18n.tr("compose.sendTitle")
        ToolTip.delay: 600
    }
}
