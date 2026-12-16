"""Attachments of the message being composed, and the rows of the
"Attach files" selection dialog.

Both models only show data that the composer bridge owns: the bridge
replaces their content with `reset_items` / `reset_rows` and they never
touch the disk. Texts that need translating are plain Msg dicts
({"key", "params"}) that QML translates.
"""

from __future__ import annotations

from PySide6.QtCore import QAbstractListModel, QByteArray, QModelIndex, Qt, Signal, Property

from ...ui_logic import attachments as rules

ROLE_NAMES = (
    "name",
    "kind",
    "lines",
    "range",
    "detail",
    "pill",
    "auto",
    "group",
    "pair",
    "side",
    "lead",
    "sides",
    "pairName",
)
_FIRST_ROLE = int(Qt.ItemDataRole.UserRole) + 1

ROW_ROLE_NAMES = (
    "name",
    "location",
    "lines",
    "size",
    "checked",
    "blocked",
    "notices",
    "error",
)


def _role_names(names) -> dict:
    return {
        _FIRST_ROLE + index: QByteArray(name.encode("ascii"))
        for index, name in enumerate(names)
    }


def chip_item(fragment: dict, languages=None) -> dict:
    """What a chip shows for a snippet: name, kind ("snippet" or "file"
    when it keeps the whole file text), line count, range text, the chip
    detail as a Msg dict (`range.lines`, prefixed by the range), the pill
    text ("name - Language - Variant", a Msg dict) and whether the variant
    was auto-detected (the "auto" tag). `languages` are the language
    entries (ui_logic.attachments.language_entries)."""
    detail = rules.chip_detail(fragment)
    entries = languages if languages is not None else rules.language_entries()
    return {
        "name": rules.display_name(fragment.get("filename"), fragment.get("label")),
        "kind": "file" if rules.is_attachment(fragment) else "snippet",
        "lines": rules.count_lines(fragment.get("code") or ""),
        "range": detail["range"],
        "detail": detail["lines"].as_dict(),
        "pill": rules.pill_label(fragment, entries).as_dict(),
        "auto": rules.auto_tag(fragment),
        "group": rules.attachment_group(fragment.get("label"), fragment.get("source")),
        "pair": "", "side": "", "lead": True, "sides": [], "pairName": "",
    }


def image_item(image: dict) -> dict:
    """What a chip shows for an image (never sent): name and size."""
    return {
        "name": image.get("name") or "",
        "kind": "image",
        "lines": 0,
        "range": "",
        "detail": {"key": "", "params": {}, "verbatim": rules.format_size(image.get("bytes") or 0)},
        "pill": {"key": "", "params": {}, "verbatim": image.get("name") or ""},
        "auto": False,
        "group": "image",
        "pair": "", "side": "", "lead": True, "sides": [], "pairName": "",
    }


class AttachmentsModel(QAbstractListModel):
    """Chips of the composer: snippets first, then images.

    Roles: name, kind ("snippet", "file" or "image"), lines, range
    ("120-160" or ""), detail (Msg dict for the small text), pill (Msg dict
    of the chip text), auto (show the "auto" tag), group (the Files tab
    section: ui_logic.attachments.attachment_group, or "image") and, for a
    pull request piece, how it pairs with the other side of its file
    (ui_logic.attachments.pr_pairs: pair, side, lead, sides) and the
    file's name (pairName; its folder is in pair). The Files tab shows one row
    per changed file: the lead row of each pair.
    """

    countChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items = []

    def roleNames(self) -> dict:
        return _role_names(ROLE_NAMES)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._items)

    def data(self, index: QModelIndex, role: int = int(Qt.ItemDataRole.DisplayRole)):
        if not index.isValid() or not 0 <= index.row() < len(self._items):
            return None
        offset = role - _FIRST_ROLE
        if 0 <= offset < len(ROLE_NAMES):
            return self._items[index.row()][ROLE_NAMES[offset]]
        return None

    @Property(int, notify=countChanged)
    def count(self) -> int:
        return len(self._items)

    @Property(int, notify=countChanged)
    def shownCount(self) -> int:
        """Rows the Files tab shows: the base and head of one changed file
        of a pull request count once (a 3-file pull request is 3 files)."""
        return sum(1 for item in self._items if item["lead"])

    @Property("QVariantMap", notify=countChanged)
    def groupCounts(self) -> dict:
        """Items per group (ui_logic.attachments.ATTACHMENT_GROUPS)."""
        counts = {group: 0 for group in rules.ATTACHMENT_GROUPS}
        for item in self._items:
            if item["lead"]:
                counts[item["group"]] = counts.get(item["group"], 0) + 1
        return counts

    def items(self) -> list:
        return [dict(item) for item in self._items]

    def reset_items(self, fragments, images, languages=None) -> None:
        """Shows the given snippets and images."""
        entries = languages if languages is not None else rules.language_entries()
        self.beginResetModel()
        items = [chip_item(f, entries) for f in fragments]
        for item, pair in zip(items, rules.pr_pairs(fragments)):
            item.update(pair)
            if pair["pair"]:
                item["pairName"] = pair["pair"].rsplit("/", 1)[-1]
        self._items = items + [image_item(i) for i in images]
        self.endResetModel()
        self.countChanged.emit()


def row_item(row: rules.Row, error) -> dict:
    """One row of the selection dialog for QML."""
    return {
        "name": row.name,
        "location": row.location,
        "lines": "-" if row.lines is None else str(row.lines),
        "size": rules.format_size(row.bytes),
        "checked": bool(row.checked),
        "blocked": row.blocker is not None,
        "notices": [notice.as_dict() for notice in rules.row_notices(row)],
        "error": error.as_dict() if error is not None else None,
    }


class SelectionModel(QAbstractListModel):
    """Files listed in the "Attach files" dialog.

    Roles: name (editable name in the send), location (folder below the
    chosen one, local only), lines ("-" when unreadable), size, checked,
    blocked (unreadable or too large: cannot be checked), notices (list of
    Msg dicts) and error (Msg dict of the name, or null).
    """

    countChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items = []

    def roleNames(self) -> dict:
        return _role_names(ROW_ROLE_NAMES)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._items)

    def data(self, index: QModelIndex, role: int = int(Qt.ItemDataRole.DisplayRole)):
        if not index.isValid() or not 0 <= index.row() < len(self._items):
            return None
        offset = role - _FIRST_ROLE
        if 0 <= offset < len(ROW_ROLE_NAMES):
            return self._items[index.row()][ROW_ROLE_NAMES[offset]]
        return None

    @Property(int, notify=countChanged)
    def count(self) -> int:
        return len(self._items)

    def items(self) -> list:
        return [dict(item) for item in self._items]

    def reset_rows(self, rows, errors) -> None:
        """Shows new rows (a new selection). `errors` maps index to Msg."""
        self.beginResetModel()
        self._items = [row_item(row, errors.get(i)) for i, row in enumerate(rows)]
        self.endResetModel()
        self.countChanged.emit()

    def refresh(self, rows, errors) -> None:
        """Updates checked state and name errors in place, so a name field
        being edited keeps its focus and cursor (no reset)."""
        if len(rows) != len(self._items):
            self.reset_rows(rows, errors)
            return
        for i, row in enumerate(rows):
            item = row_item(row, errors.get(i))
            if item != self._items[i]:
                self._items[i] = item
                index = self.index(i, 0)
                self.dataChanged.emit(index, index)
