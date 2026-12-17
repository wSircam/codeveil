import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

// Lines under the message box: setup missing, home folder permissions,
// reading files, the composer notice and errors, and the usage note.
ColumnLayout {
    id: status
    spacing: 6
    // Text for screen readers (the composer announces it).
    signal announced(string message)

    // Setup is missing in a chat that already has history (a new draft
    // shows the empty state instead): point to the provider setup.
    RowLayout {
        Layout.fillWidth: true
        visible: startup.needsSetup && !startup.draftBlocked
        spacing: 10
        Text {
            Layout.fillWidth: true
            text: I18n.tr("startup.composerNotice")
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.error
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
        }
        AccentButton {
            objectName: "setupNoticeButton"
            outlined: true
            text: I18n.tr("startup.composerNoticeButton")
            onClicked: startup.openSettings()
        }
    }

    // CODEVEIL_HOME can be read by other accounts (checked at startup).
    Text {
        objectName: "homePermsNotice"
        Layout.fillWidth: true
        visible: text !== ""
        text: Msg.tr(startup.homeNotice)
        wrapMode: Text.Wrap
        font.family: Theme.sans
        font.pixelSize: Theme.fontSmall
        color: Theme.error
        Accessible.role: Accessible.AlertMessage
        Accessible.name: text
    }

    // Reading files (with the spinner), or a composer notice.
    LoadingLabel {
        visible: composer.scanning
        text: I18n.tr("desktop.composer.reading")
        pixelSize: Theme.fontSmall
        onVisibleChanged: if (visible) status.announced(text)
    }
    Text {
        Layout.fillWidth: true
        visible: text !== ""
        text: composer.scanning || composer.fetchingPr ? "" : Msg.tr(composer.notice)
        wrapMode: Text.Wrap
        font.family: Theme.sans
        font.pixelSize: Theme.fontSmall
        color: Theme.subtle
        Accessible.role: Accessible.StaticText
        Accessible.name: text
        onTextChanged: (value) => status.announced(value)
    }

    // Send and attach errors (provider errors verbatim after their label).
    // A send blocked for leaks gets a Review button: it opens the leak
    // report in the right panel, where the user can send anyway.
    RowLayout {
        Layout.fillWidth: true
        visible: errorText.text !== ""
        spacing: 10
        Text {
            id: errorText
            Layout.fillWidth: true
            text: Msg.tr(composer.error)
            wrapMode: Text.Wrap
            font.family: Theme.sans
            font.pixelSize: Theme.fontSmall
            color: Theme.error
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
            onTextChanged: (value) => status.announced(value)
        }
        AccentButton {
            objectName: "leaksReviewButton"
            visible: composer.errorOffersReview
            outlined: true
            text: I18n.tr("send.leaksReview")
            onClicked: composer.review()
        }
    }

    // Usage warning, always visible under the box.
    Text {
        Layout.fillWidth: true
        Layout.topMargin: 2
        text: I18n.tr("desktop.footer.note") + " "
              + "<a href=\"#\" style=\"color:" + Theme.subtle + "\">"
              + I18n.tr("desktop.footer.whatIsSent") + "</a>"
        textFormat: Text.RichText
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        font.family: Theme.sans
        font.pixelSize: Theme.fontSmall
        color: Theme.subtle
        linkColor: Theme.subtle
        onLinkActivated: events.reviewRequested()
        HoverHandler { cursorShape: parent.hoveredLink !== "" ? Qt.PointingHandCursor : Qt.ArrowCursor }
    }
}
