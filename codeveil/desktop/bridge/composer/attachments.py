"""Files, folders and images attached to the message: the selection
dialog (AttachmentsDialog), removing and opening attachments. Images are
never sent."""

from __future__ import annotations

import mimetypes
import os

from PySide6.QtCore import Property, Slot
from PySide6.QtGui import QGuiApplication

from ....ui_logic import attachments as att

from .helpers import msg_dict, local_path, scan_files, scan_folder
from .signals import ComposerSignals


# Property notify signals.
selectionChanged = ComposerSignals.selectionChanged


class AttachmentsMixin(ComposerSignals):
    """Part of ComposerBridge (see bridge.py)."""

    @Slot("QVariantList")
    def attachFiles(self, urls) -> None:
        paths = [local_path(u) for u in urls or []]
        self._scan(lambda: scan_files(paths))

    @Slot("QVariant")
    def attachFolder(self, url) -> None:
        root = local_path(url)
        if root:
            self._scan(lambda: scan_folder(root))

    def _scan(self, list_entries) -> None:
        """Lists and reads the chosen files on a worker (process_files),
        then opens the selection dialog."""
        if self.ctx is None or self._scanning:
            return
        self._error = None
        self._scanning = True
        self.stateChanged.emit()
        extensions = self._extensions()

        def work():
            return att.process_files(list_entries(), extensions)

        def done(selection):
            self._scanning = False
            if selection.error is not None:
                self._set_error_msg(selection.error)
                return
            if not selection.rows:
                self.stateChanged.emit()
                return
            self._rows = selection.rows
            self._selection_meta = selection
            self._selection.reset_rows(self._rows, {})
            self._evaluate()
            self.stateChanged.emit()
            self.selectionReady.emit()

        def failed(error):
            self._scanning = False
            self._set_error_from(error)

        self.ctx.tasks.run(work, done, failed)

    def _evaluate(self):
        evaluation = att.evaluate_selection(self._rows, self._fragments, self._extensions(),
                                            self._chat.get("blocks") or ())
        self._evaluation = evaluation
        self._selection.refresh(self._rows, evaluation.row_errors)
        self.selectionChanged.emit()
        return evaluation

    @Property("QVariant", notify=selectionChanged)
    def selectionSummary(self):
        meta = self._selection_meta
        return msg_dict(meta.summary) if meta is not None else None

    @Property(bool, notify=selectionChanged)
    def selectionWithLocation(self) -> bool:
        meta = self._selection_meta
        return bool(meta and meta.with_location)

    @Property("QVariant", notify=selectionChanged)
    def selectionStatus(self):
        if not self._rows or self._evaluation is None:
            return None
        return msg_dict(self._evaluation.status)

    @Property("QVariant", notify=selectionChanged)
    def selectionBlocker(self):
        if not self._rows or self._evaluation is None:
            return None
        return msg_dict(self._evaluation.blocker)

    @Property(bool, notify=selectionChanged)
    def selectionCanAdd(self) -> bool:
        return bool(self._rows) and self._evaluation is not None and self._evaluation.can_add

    @Slot(int, bool)
    def setRowChecked(self, index: int, checked: bool) -> None:
        if 0 <= index < len(self._rows) and self._rows[index].blocker is None:
            self._rows[index].checked = bool(checked)
            self._evaluate()

    @Slot(int, str)
    def setRowName(self, index: int, name: str) -> None:
        if 0 <= index < len(self._rows):
            self._rows[index].name = str(name)
            self._evaluate()

    @Slot(bool)
    def checkAll(self, checked: bool) -> None:
        att.check_all(self._rows, checked)
        self._evaluate()

    @Slot(result=bool)
    def addSelection(self) -> bool:
        """Turns the checked rows into snippet chips (addSelected). False
        while the selection is not valid."""
        added = att.add_selected(self._rows, self._fragments, self._extensions(),
                                 self._chat.get("blocks") or ())
        if added is None:
            self._evaluate()
            return False
        self._fragments.extend(added)
        self.cancelSelection()
        self._refresh_chips()
        return True

    @Slot()
    def cancelSelection(self) -> None:
        """Drops the rows (and the file texts they hold)."""
        self._rows = []
        self._selection_meta = None
        self._selection.reset_rows([], {})
        self.selectionChanged.emit()

    def _add_image(self, name, mime_type, size):
        error = att.check_image(len(self._images), size)
        if error is None:
            self._images.append({"name": att.image_name(name, mime_type, len(self._images)),
                                 "bytes": size})
        return error

    def _images_added(self, errors) -> None:
        self._refresh_chips()
        if errors:
            self._set_error_msg(errors[0])
        elif self._images:
            self._set_error_msg(att.image_notice())

    @Slot("QVariantList")
    def attachImages(self, urls) -> None:
        errors = []
        for url in urls or []:
            path = local_path(url)
            mime_type = mimetypes.guess_type(path)[0] or ""
            if not att.is_image(mime_type):
                continue
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            error = self._add_image(os.path.basename(path), mime_type, size)
            if error is not None:
                errors.append(error)
        self._images_added(errors)

    @Slot(result=bool)
    def pasteImage(self) -> bool:
        """Ctrl+V with an image in the clipboard adds an image chip. False
        when the clipboard holds no image (the field pastes text)."""
        clipboard = QGuiApplication.clipboard()
        data = clipboard.mimeData() if clipboard is not None else None
        if data is None or not data.hasImage() or not self.inputEnabled:
            return False
        image = clipboard.image()
        if image.isNull():
            return False
        error = self._add_image("", "image/png", int(image.sizeInBytes()))
        self._images_added([error] if error is not None else [])
        return True
