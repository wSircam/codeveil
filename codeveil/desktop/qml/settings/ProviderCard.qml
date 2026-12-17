import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// One provider. Collapsed: a summary with Edit and Remove. Open: the name
// as the heading (with Close) and three blocks, each with its own actions:
// Connection (the fields, Save / Cancel), API key and Models. Only one card is open
// at a time (the page keeps the registry). Cancel of a card that was opened
// folded goes back to the folded state.
Rectangle {
    id: root
    property var page               // ProvidersPage: openName, activeCard, pending, flash, release()
    property var info: ({})         // the model row (or an empty provider for a new one)
    property bool isNew: false
    readonly property string name: info.name || ""
    readonly property bool open: isNew || (page.openName !== "" && page.openName === name)
    property bool fieldsShown: isNew   // the fields are unfolded (otherwise only the summary)
    property bool foldedOrigin: false
    property bool busy: false
    // Models as a JS array that only changes when their content does, so
    // an open model editor survives unrelated updates (a key was saved...).
    property string modelsJson: JSON.stringify(info.models || [])
    property var modelsList: JSON.parse(modelsJson)

    function dirty() {
        if (!open) return false
        if (isNew) return fields.dirty() || firstModel.dirty()
        return fields.dirty() || modelsSection.dirty()
    }
    function modelDirty() { return open && !isNew && modelsSection.dirty() }
    // Opened by the startup target: the key field or the models in focus.
    // Scrolls the focused field or button into view.
    function focusTarget(key) {
        const item = key ? keySection.focusKey() : modelsSection.focusAdd()
        page.ensureVisible(item)
    }
    function notify(text, kind) { msg.autoClear = true; msg.notify(text, kind) }
    function focusFirst() {
        if (fieldsShown || isNew) fields.focusField("")
        else editButton.forceActiveFocus()
    }
    function closeCard() {
        if (isNew) {
            page.adding = false
            return
        }
        page.openName = ""
        fieldsShown = false
        foldedOrigin = false
        fields.load()
        msg.clear()
        editButton.forceActiveFocus()
    }
    function saveFailed(result) {
        busy = false
        notify(SettingsText.text(result.message), "error")
        const field = result.field || ""
        if (isNew && field.indexOf("st-model") === 0) {
            firstModel.focusField(field)
            firstModel.invalidField = field
        } else {
            fields.focusField(field)
        }
    }
    // The key question of a type or baseURL change was cancelled: nothing
    // was saved and the fields keep the edits.
    function saveCancelled() {
        busy = false
        msg.clear()
        fields.focusField("")
    }
    function save() {
        if (!isNew && modelsSection.dirty()) {
            notify(I18n.tr("settings.provider.saveModelFirst"), "error")
            modelsSection.focusEditor()
            return
        }
        const data = fields.read()
        if (isNew) data.models = [firstModel.read()]
        const tag = SettingsText.newTag("prov")
        page.pending[tag] = { kind: "save", card: root, name: data.name, original: isNew ? "" : root.name }
        busy = true
        notify(I18n.tr("settings.saving"), "busy")
        settings.saveProvider(tag, isNew ? "" : root.name, data)
    }
    function cancel() {
        if (!isNew && foldedOrigin) {
            fields.load()
            fieldsShown = false
            msg.clear()
            editButton.forceActiveFocus()
        } else {
            closeCard()
        }
    }
    // The page saved this card's provider: fold the fields into the summary.
    function consumeFlash() {
        const flash = page.flash
        if (!flash || flash.name !== name || !open) return
        fieldsShown = false
        foldedOrigin = false
        busy = false
        fields.load()
        msg.autoClear = !flash.isNew
        msg.notify(flash.isNew ? I18n.tr("settings.provider.savedNew") : I18n.tr("settings.savedCard"), "ok")
        if (flash.isNew) keySection.focusKey()
        else editButton.forceActiveFocus()
    }

    onOpenChanged: {
        if (open) {
            page.activeCard = root
        } else {
            if (page.activeCard === root) page.activeCard = null
            // Closed (also when the dialog was closed): back to the summary.
            fieldsShown = false
            foldedOrigin = false
            busy = false
            fields.load()
            msg.clear()
            confirm.visible = false
            modelsSection.closeEditor(false)
        }
    }
    Component.onCompleted: if (open) page.activeCard = root
    Component.onDestruction: if (page && page.activeCard === root) page.activeCard = null
    Connections {
        target: root.page
        function onFlashChanged() { root.consumeFlash() }
    }

    Layout.fillWidth: true
    implicitHeight: column.implicitHeight + 28
    radius: 8
    color: Theme.raised
    border.color: open ? Theme.subtle : Theme.border
    Accessible.role: Accessible.Grouping
    Accessible.name: isNew ? I18n.tr("settings.provider.new")
                           : I18n.tr("settings.provider.cardLabel", { name: root.name })

    ColumnLayout {
        id: column
        x: 14
        y: 14
        width: root.width - 28
        spacing: 10

        // Open saved provider: its name is the heading, with Close. Below it
        // four blocks, each with its own actions: Connection, API key, Models
        // and Test connection.
        RowLayout {
            objectName: "provider-heading-" + root.name
            Layout.fillWidth: true
            visible: root.open && !root.isNew
            spacing: 10
            Text {
                Layout.fillWidth: true
                text: root.name
                elide: Text.ElideRight
                Accessible.role: Accessible.Heading
                Accessible.name: text
                font.family: Theme.sans
                font.pixelSize: 16
                font.weight: Font.DemiBold
                color: Theme.text
            }
            AccentButton {
                objectName: "close-" + root.name
                outlined: true
                text: I18n.tr("common.close")
                Accessible.name: I18n.tr("settings.provider.closeLabel", { name: root.name })
                onClicked: root.closeCard()
            }
        }

        SettingsBlock {
            objectName: "connection-block-" + root.name
            framed: root.open && !root.isNew
            title: I18n.tr("settings.provider.connection")

            // Summary: name, a label/value list, and the buttons. When open it
            // becomes the read-only view of the Connection block.
            RowLayout {
                Layout.fillWidth: true
                visible: !root.isNew && !(root.open && root.fieldsShown)
                spacing: 10
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignTop
                    spacing: 4
                    Text {
                        Layout.fillWidth: true
                        visible: !root.open
                        text: root.name
                        elide: Text.ElideRight
                        font.family: Theme.sans
                        font.pixelSize: 14
                        font.weight: Font.DemiBold
                        color: Theme.text
                    }
                    Repeater {
                        // Open: only the connection rows (the key and the models
                    // have their own blocks below).
                    model: (root.info.rows || []).filter(row => !root.open
                        || (row.id !== "models" && row.id !== "key"))
                        delegate: RowLayout {
                            id: detail
                            required property var modelData
                            Layout.fillWidth: true
                            spacing: 10
                            Text {
                                Layout.preferredWidth: 84
                                Layout.alignment: Qt.AlignTop
                                text: SettingsText.text(detail.modelData.label)
                                font.family: Theme.sans
                                font.pixelSize: Theme.fontSmall
                                color: Theme.subtle
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 1
                                Repeater {
                                    model: detail.modelData.values
                                    delegate: Item {
                                        id: valueItem
                                        required property var modelData
                                        readonly property bool isBadge: detail.modelData.status !== ""
                                        Layout.fillWidth: true
                                        implicitHeight: isBadge ? badge.height : plain.implicitHeight
                                        Text {
                                            id: plain
                                            visible: !valueItem.isBadge
                                            width: parent.width
                                            text: SettingsText.text(valueItem.modelData)
                                            wrapMode: Text.WrapAnywhere
                                            font.family: detail.modelData.id === "url" ? Theme.mono : Theme.sans
                                            font.pixelSize: Theme.fontBody
                                            color: Theme.text
                                        }
                                        Rectangle {
                                            id: badge
                                            visible: valueItem.isBadge
                                            width: badgeText.implicitWidth + 14
                                            height: 20
                                            radius: 4
                                            color: detail.modelData.status === "saved" ? Theme.accentSoft : "transparent"
                                            border.color: detail.modelData.status === "saved" ? Theme.border : Theme.error
                                            Text {
                                                id: badgeText
                                                anchors.centerIn: parent
                                                text: SettingsText.text(valueItem.modelData)
                                                font.family: Theme.sans
                                                font.pixelSize: Theme.fontSmall
                                                font.weight: detail.modelData.status === "saved" ? Font.Medium : Font.DemiBold
                                                color: detail.modelData.status === "saved" ? Theme.text : Theme.error
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                ColumnLayout {
                    Layout.alignment: Qt.AlignTop
                    spacing: 6
                    AccentButton {
                        id: editButton
                        objectName: "edit-" + root.name
                        Layout.minimumWidth: 88
                        outlined: true
                        text: I18n.tr("common.edit")
                        Accessible.name: I18n.tr("settings.provider.editLabel", { name: root.name })
                        onClicked: {
                            if (!root.page.release(root)) return
                            root.foldedOrigin = root.open
                            root.page.openName = root.name
                            root.fieldsShown = true
                            fields.load()
                            fields.focusField("")
                        }
                    }
                    AccentButton {
                        id: removeButton
                        objectName: "remove-" + root.name
                        Layout.minimumWidth: 88
                        visible: !root.open
                        outlined: true
                        text: root.open ? I18n.tr("common.close") : I18n.tr("common.remove")
                        Accessible.name: root.open ? I18n.tr("settings.provider.closeLabel", { name: root.name })
                                                   : I18n.tr("settings.provider.removeLabel", { name: root.name })
                        onClicked: {
                            if (root.open) {
                                root.closeCard()
                                return
                            }
                            if (!root.page.release(null)) return
                            confirm.show()
                        }
                    }
                }
            }

            ConfirmRow {
                id: confirm
                ident: root.name
                text: I18n.tr("settings.provider.removeConfirm", { name: root.name })
                onDismissed: removeButton.forceActiveFocus()
                onConfirmed: {
                    const tag = SettingsText.newTag("prov")
                    root.page.pending[tag] = { kind: "remove", card: root, name: root.name }
                    root.notify(I18n.tr("settings.removing"), "busy")
                    settings.removeProvider(tag, root.name)
                }
            }

            // The fields.
            ColumnLayout {
                Layout.fillWidth: true
                visible: root.fieldsShown || root.isNew
                spacing: 10
                Text {
                    Layout.fillWidth: true
                    visible: root.isNew
                    text: I18n.tr("settings.provider.new")
                    font.family: Theme.sans
                    font.pixelSize: 14
                    font.weight: Font.DemiBold
                    color: Theme.text
                }
                ProviderFields {
                    id: fields
                    info: root.info
                    saved: !root.isNew
                }
                SectionTitle {
                    visible: root.isNew
                    text: I18n.tr("settings.provider.firstModel")
                }
                ModelFields {
                    id: firstModel
                    visible: root.isNew
                    initial: ({})
                }
            }
            CardMessage { id: msg; objectName: "card-message-" + root.name }
            EditButtons {
                ident: "provider-"
                visible: root.fieldsShown || root.isNew
                what: root.isNew ? I18n.tr("settings.provider.whatNew")
                                 : I18n.tr("settings.provider.what", { name: root.name })
                busy: root.busy
                onSave: root.save()
                onCancel: root.cancel()
            }
        }

        // API key, models and connection test of a saved provider that is
        // open, each in its own block with its own actions. The test comes
        // last: it needs a model to pick.
        SettingsBlock {
            objectName: "key-block-" + root.name
            visible: root.open && !root.isNew
            KeySection {
                id: keySection
                Layout.fillWidth: true
                providerName: root.name
                keyStatus: root.info.keyStatus || "not_configured"
                keyStorage: root.info.keyStorage || ""
            }
        }
        SettingsBlock {
            objectName: "models-block-" + root.name
            visible: root.open && !root.isNew
            title: I18n.tr("settings.model.title")
            ModelsSection {
                id: modelsSection
                Layout.fillWidth: true
                providerName: root.name
                models: root.modelsList
            }
        }
        SettingsBlock {
            objectName: "test-block-" + root.name
            visible: root.open && !root.isNew
            title: I18n.tr("settings.test.title")
            TestSection {
                Layout.fillWidth: true
                providerName: root.name
                models: root.modelsList
            }
        }
        Note {
            visible: root.isNew
            text: I18n.tr("settings.provider.keyLater")
        }
    }
}
