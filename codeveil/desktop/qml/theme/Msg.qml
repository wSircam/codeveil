pragma Singleton
import QtQuick

// Translates the message dicts the bridges return: {key, params, verbatim?}.
// A param that is itself such a dict is translated first; "verbatim" (a
// provider error, a size) is appended untranslated. Goes through I18n, so
// bindings that call it follow language changes.
QtObject {
    function isMsg(value) {
        return value !== null && value !== undefined && typeof value === "object"
            && (value.key !== undefined || value.verbatim !== undefined)
    }

    function tr(message) {
        if (!isMsg(message))
            return ""
        const params = {}
        const source = message.params || {}
        for (const name in source) {
            const value = source[name]
            params[name] = isMsg(value) ? tr(value) : value
        }
        let text = message.key ? I18n.tr(message.key, params) : ""
        if (message.verbatim)
            text = text ? text + " " + message.verbatim : message.verbatim
        return text
    }
}
