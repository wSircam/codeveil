pragma Singleton
import QtQuick

// Translation helpers for the settings screens. Values coming from the
// bridge are plain text, {key, params} messages or service error objects;
// the bridge translates all three (provider errors stay verbatim).
QtObject {
    property int counter: 0

    // Unique tag for one asynchronous operation (see SettingsBridge.done).
    function newTag(prefix) {
        counter += 1
        return prefix + ":" + counter
    }

    // Text of a plain string, a message or an error object.
    function text(value) {
        const lang = i18n.language  // dependency only: re-evaluates on a language change
        return settings.text(value)
    }

    // Text of several parts joined with a middle dot (model summaries).
    function joined(parts) {
        const lang = i18n.language
        return (parts || []).map(part => settings.text(part)).join("  \u00b7  ")
    }

    // Texts of a list of messages joined with a space (save notices).
    function notices(list) {
        const lang = i18n.language
        return (list || []).map(item => settings.text(item)).join(" ")
    }
}
