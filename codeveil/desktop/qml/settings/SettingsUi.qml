pragma Singleton
import QtQuick

// State shared by the settings dialog and its pages: the footer lines and
// the signals the dialog sends to every item.
QtObject {
    // Footer lines of the dialog (a status note and an error).
    property string status: ""
    property string error: ""
    // The dialog is closing or reopening: fields that autosave must save
    // what was typed, and key fields must be emptied.
    signal flushRequested()
    signal clearKeys()

    function reset() {
        status = ""
        error = ""
    }
}
