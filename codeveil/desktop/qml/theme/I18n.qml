pragma Singleton
import QtQuick

// Thin wrapper over the Python translator (context property `i18n`).
// Reading `i18n.language` inside tr() makes every binding that calls it
// re-evaluate when the language changes.
QtObject {
    function tr(key, params) {
        const lang = i18n.language  // dependency only
        return i18n.tr(key, params || {})
    }

    // Display message {key, params, verbatim?} of a service error object.
    function errorDisplay(error) {
        return i18n.errorDisplay(error)
    }
}
