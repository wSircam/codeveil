"""Signals of the composer bridge.

They live on a plain base class that every part of ComposerBridge
inherits, so a part can name a signal (as a Property notify or with
emit) without importing the bridge."""

from PySide6.QtCore import Signal


class ComposerSignals:
    """Signals of ComposerBridge (Qt registers them on the QObject)."""

    # Derived state (selectors, buttons, tokens, error...) changed.
    stateChanged = Signal()
    # Pull request files were not sent: the files chip blinks.
    skippedAttention = Signal()
    textChanged = Signal()
    # A pull request file's preview (pairPreview): its index and
    # {"segments": [file boxes as review.focused_segments], "error"}.
    pairPreviewReady = Signal(int, "QVariant")
    # The bridge replaced the text (send cleared it, a failed send put it back).
    textReplaced = Signal(str)
    # The selection dialog data changed / is ready to be shown.
    selectionChanged = Signal()
    selectionReady = Signal()
    # The Context panel asks the composer to open an attachment (index).
    snippetRequested = Signal(int)
    # Code found in the message box ({segment, hint, code, languageId,
    # languageNameKey, name}): the box offers to turn it into a snippet.
    codeFound = Signal("QVariantMap")
    tokenPartsChanged = Signal()
    # -- review before sending (review_gate.py) ---------------------------------
    reviewGateChanged = Signal()
