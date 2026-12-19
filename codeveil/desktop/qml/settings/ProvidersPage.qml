import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Providers and models: cards with a summary, inline editing, the API key
// and the connection test. Each change is saved when its card is saved.
SettingsPage {
    id: pageRoot
    objectName: "providersPage"
    title: I18n.tr("settings.providers.title")

    property string openName: ""      // name of the saved provider whose card is open
    property bool adding: false       // the card of a new provider is shown
    property var activeCard: null     // the open card (at most one)
    property var pending: ({})        // tag -> operation started by a card
    property var flash: ({ name: "", isNew: false, n: 0 })

    // Frees the place to open `target` (null: nothing is opened, but nothing
    // may be left half-edited). Returns false when the open card has changes:
    // it warns in its own card and keeps the focus.
    function release(target) {
        const card = activeCard
        if (!card || card === target) return true
        if (card.dirty()) {
            card.notify(I18n.tr("settings.provider.saveFirst"), "error")
            card.focusFirst()
            return false
        }
        card.closeCard()
        return true
    }
    // The open card with changes, as {what}: the text for the discard notice.
    function unsaved() {
        const card = activeCard
        if (!card || !card.dirty()) return null
        if (card.modelDirty()) return { what: I18n.tr("settings.discard.model") }
        return { what: card.isNew ? I18n.tr("settings.discard.newProvider")
                                  : I18n.tr("settings.discard.provider") }
    }
    function focusUnsaved() { if (activeCard) activeCard.focusFirst() }
    // The startup target ({isNew} or {provider, key}) waits for the data to
    // load, then opens the new provider card or the named provider's card.
    property var target: ({})
    function applyTarget() {
        const t = target
        target = ({})
        if (t.isNew) {
            adding = true
        } else if (t.provider && settings.loaded) {
            if (!release(null)) return
            openName = t.provider
            Qt.callLater(function () { if (activeCard) activeCard.focusTarget(t.key === true) })
        }
    }
    // Back to the confirmed state (the dialog was closed or reopened).
    function reset() {
        openName = ""
        adding = false
        activeCard = null
    }

    Connections {
        target: settings
        function onStateChanged() {
            if (pageRoot.target.isNew || pageRoot.target.provider) pageRoot.applyTarget()
        }
        function onDone(tag, result) {
            const item = pageRoot.pending[tag]
            if (!item) return
            delete pageRoot.pending[tag]
            const notices = result.ok && result.notices.length ? " " + SettingsText.notices(result.notices) : ""
            if (item.kind === "remove") {
                if (result.ok) {
                    if (pageRoot.openName === item.name) pageRoot.openName = ""
                    SettingsUi.status = I18n.tr("settings.provider.removed", { name: item.name }) + notices
                    addButton.forceActiveFocus()
                } else if (item.card) {
                    item.card.notify(SettingsText.text(result.message), "error")
                }
                return
            }
            if (result.cancelled) {
                if (item.card) item.card.saveCancelled()
                return
            }
            if (result.ok) {
                const isNew = item.original === ""
                if (isNew) pageRoot.adding = false
                pageRoot.openName = item.name
                pageRoot.flash = { name: item.name, isNew: isNew, n: pageRoot.flash.n + 1 }
                if (notices !== "") SettingsUi.status = notices.trim()
            } else if (item.card) {
                item.card.saveFailed(result)
            }
        }
    }

    Note {
        text: I18n.tr(settings.keyStorage === "file"
                      ? "settings.providers.noteFile" : "settings.providers.note")
    }

    // Keep key / Clear key / Cancel when a save changes the type or baseURL
    // of a provider with a saved key.
    RetargetDialog { id: retargetDialog }

    Repeater {
        model: settings.providers
        delegate: ProviderCard {
            required property var model
            page: pageRoot
            info: model
        }
    }
    Note {
        visible: settings.loaded && settings.providerCount === 0 && !pageRoot.adding
        text: I18n.tr("settings.provider.none")
    }
    Loader {
        Layout.fillWidth: true
        active: pageRoot.adding
        visible: active
        sourceComponent: ProviderCard {
            page: pageRoot
            isNew: true
            info: ({ name: "", type: "openai", baseUrl: "", maxTokens: "", timeout: "",
                     models: [], rows: [], keyStatus: "not_configured" })
        }
        onLoaded: { item.focusFirst(); pageRoot.ensureVisible(item) }
    }
    AccentButton {
        id: addButton
        objectName: "addProviderButton"
        outlined: true
        text: I18n.tr("settings.providers.add")
        onClicked: {
            if (!pageRoot.release(null)) return
            pageRoot.adding = true
        }
    }

    // Keys left behind by providers that were removed.
    ColumnLayout {
        Layout.fillWidth: true
        visible: settings.orphanKeys.length > 0
        spacing: 6
        Layout.topMargin: 8
        SectionTitle { text: I18n.tr("settings.orphans.title") }
        Note { text: I18n.tr("settings.orphans.note") }
        Repeater {
            model: settings.orphanKeys
            delegate: OrphanRow {
                required property string modelData
                keyName: modelData
            }
        }
    }
}
