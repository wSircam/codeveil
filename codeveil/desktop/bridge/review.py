"""Preview before sending and last send review (right panel)."""

from __future__ import annotations

from PySide6.QtCore import Property, QObject


class ReviewBridge(QObject):
    """Preview before sending and last send review.

    Will expose: the final text segments, review findings, the risk checkbox
    state, sensitive terms and the copy, send and back slots. Owned by the
    right panel work package.
    """

    def __init__(self, parent=None):
        super().__init__(parent)

    @Property(bool, constant=True)
    def hasPreview(self) -> bool:
        return False
