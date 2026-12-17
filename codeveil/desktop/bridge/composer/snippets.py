"""Snippet chips and the snippet dialog: language and variant,
ranges, pasted code offered as a snippet."""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, Slot

from .... import languages as _languages
from ....ui_logic import attachments as att
from ....ui_logic import pasted_code
from ....ui_logic.messages import msg

from .helpers import msg_dict
from .signals import ComposerSignals


class SnippetsMixin(ComposerSignals):
    """Part of ComposerBridge (see bridge.py)."""

    @Property(QObject, constant=True)
    def codeLines(self):
        """Lines of the large text the snippet dialog shows (CodeLinesModel)."""
        return self._code_lines

    def _language_view(self, entry) -> dict:
        """A language entry for QML: {id, nameKey, extensions, variants:
        [{id, nameKey}]} (variants include the generic one first; empty when
        the language declares none and the Variant combo is hidden)."""
        return {
            "id": entry["id"],
            "nameKey": entry["name_key"],
            "extensions": list(entry["extensions"]),
            "variants": [{"id": v["id"], "nameKey": v["name_key"]}
                         for v in att.variant_options(entry)],
        }

    @Slot(int, result="QVariantMap")
    def snippetInfo(self, index: int) -> dict:
        """Data to open the snippet dialog; index -1 is a new snippet.

        languages: the Language combo items (used in this chat first, then
        alphabetical; `divider` is the index of the first unused one or -1).
        languageIndex: the selected language, -1 for none (a new snippet in
        a new chat); a new snippet preselects the language of the last
        snippet added in this chat. locked: an attached file, whose language
        is fixed by its extension. large: the code is shown in the
        read-only line view (codeLines) instead of a text area."""
        fragment = self._fragments[index] if 0 <= index < len(self._fragments) else None
        entries = self._languages()
        options = att.language_options(entries, self._chat.get("blocks"), self._fragments)
        items = options["items"]
        ids = [entry["id"] for entry in items]
        if fragment is not None:
            entry = att.language_of_name(fragment.get("filename"), entries)
            language_id = entry["id"] if entry else ""
        else:
            language_id = att.last_language(self._chat.get("blocks"), self._fragments, entries)
        attachment = fragment is not None and att.is_attachment(fragment)
        text = (fragment or {}).get("full") if attachment else (fragment or {}).get("code")
        large = att.is_large_text(text or "")
        self._dialog_large = large
        info = {
            "isNew": fragment is None,
            "name": (fragment or {}).get("filename") or "",
            "code": "" if large else ((fragment or {}).get("code") or ""),
            "languages": [self._language_view(entry) for entry in items],
            "divider": options["divider"],
            "languageIndex": ids.index(language_id) if language_id in ids else -1,
            "variant": (fragment or {}).get("variant") or "",
            "variantAuto": att.auto_tag(fragment or {}),
            # A variant chosen by hand stays final: no detection on that snippet.
            "variantTouched": fragment is not None and not (fragment or {}).get("variant_auto"),
            "locked": attachment,
            "large": large,
            "attachment": attachment,
            "from": "",
            "to": "",
            "note": None,
        }
        if large:
            first = (fragment or {}).get("from") if attachment else None
            self._code_lines.set_text((fragment or {}).get("code") or "", first or 1)
        else:
            self._code_lines.clear()
        if attachment:
            total = att.count_lines(fragment["full"])
            info.update({
                "from": "" if fragment.get("from") is None else str(fragment["from"]),
                "to": "" if fragment.get("to") is None else str(fragment["to"]),
                "note": msg_dict(msg("range.note", total=total)),
            })
        return info

    @Slot(int, str, str, result="QVariantMap")
    def snippetSegment(self, index: int, from_text: str, to_text: str) -> dict:
        """Segment shown while the range fields change: {code} or {error};
        in the large view {large: true} and codeLines shows the segment."""
        if not 0 <= index < len(self._fragments) or not att.is_attachment(self._fragments[index]):
            return {}
        fragment = self._fragments[index]
        result = att.parse_range(from_text, to_text, att.count_lines(fragment["full"]))
        if result.error:
            return {"error": msg_dict(result.error)}
        code = att.line_segment(fragment["full"], result.start, result.end)
        if self._dialog_large:
            self._code_lines.set_text(code, result.start or 1)
            return {"large": True}
        return {"code": code}

    @Slot(str, result=str)
    def languageForName(self, name: str) -> str:
        """Language id of a typed file name's extension, or "" (the
        extension decides the language)."""
        entry = att.language_of_name(name, self._languages())
        return entry["id"] if entry else ""

    @Slot(str, str, result=str)
    def renameForLanguage(self, name: str, language_id: str) -> str:
        """The file name after choosing a language (its extension follows)."""
        return att.rename_for_language(name, att.entry_by_id(self._languages(), language_id))

    @Slot(str, str, bool, str, result="QVariantMap")
    def variantState(self, language_id: str, code: str, touched: bool, current: str) -> dict:
        """Variant combo state after detecting on the code:
        {variant, auto, glow} (ui_logic.attachments.variant_after_detection).
        Only the first 256 KB of the code are searched."""
        entry = att.entry_by_id(self._languages(), language_id)
        detected = "" if touched else att.detect_variant(entry, code)
        return att.variant_after_detection(bool(touched), str(current or ""), detected)

    @Slot(int, str, str, str, bool, str, str, str, result="QVariantMap")
    def saveSnippet(self, index: int, name: str, language_id: str, variant_id: str,
                    variant_auto: bool, code: str, from_text: str = "",
                    to_text: str = "") -> dict:
        """Creates (index -1) or edits a snippet. {} when saved, else
        {"error": Msg dict}. In the large view the code is not edited: the
        snippet keeps its own."""
        editing = self._fragments[index] if 0 <= index < len(self._fragments) else None
        entries = self._languages()
        if editing is not None and self._dialog_large and not att.is_attachment(editing):
            code = editing.get("code") or ""
        elif editing is None or not att.is_attachment(editing):
            # Typed or pasted code moves to the left (see tidy_indent).
            code = pasted_code.tidy_indent(code)
        error = att.save_fragment(self._fragments, name, code,
                                  att.entry_by_id(entries, language_id), entries, editing,
                                  from_text, to_text, variant_id, variant_auto)
        if error is not None:
            return {"error": msg_dict(error)}
        self._refresh_chips()
        return {}

    def _code_offer(self, text: str, offset: int = 0) -> dict:
        """{segment, hint, code, languageId, languageNameKey, name} for the
        code in `text` (offset: where `text` starts in the message), or {}."""
        found = pasted_code.find_code(text)
        if found is None:
            return {}
        entries = self._languages()
        language_id = pasted_code.guess_language(found.code, found.fence_tag,
                                                 [entry["id"] for entry in entries])
        entry = att.entry_by_id(entries, language_id)
        taken = [_languages.split_filename(fragment.get("filename") or "")[0]
                 for fragment in self._fragments]
        stem = pasted_code.suggest_name(found.code, taken, language_id)
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        return {
            "segment": normalized[found.start:found.end],
            "hint": offset + found.start,
            "code": found.code,
            "languageId": language_id,
            "languageNameKey": entry["name_key"] if entry else "",
            "name": stem + entry["extensions"][0] if entry and entry["extensions"] else stem,
        }

    @Slot(str, int, result="QVariantMap")
    def pastedCode(self, text: str, offset: int) -> dict:
        """The snippet offer for text just pasted at `offset` of the
        message, or {} when it does not look like code."""
        if not self.inputEnabled:
            return {}
        return self._code_offer(str(text or ""), int(offset))

    @Slot(str, int)
    def takeCode(self, segment: str, hint: int) -> None:
        """The code became a snippet: it leaves the message (at `hint` when
        it is still there, else where it is found; nothing when it is gone)."""
        text = pasted_code.remove_segment(self._text, str(segment or ""), int(hint))
        if text != self._text:
            self._replace_text(text)
            self.stateChanged.emit()

    @Slot(int)
    def removeAttachment(self, index: int) -> None:
        """Removes a chip (snippets first, then images)."""
        if 0 <= index < len(self._fragments):
            del self._fragments[index]
        elif 0 <= index - len(self._fragments) < len(self._images):
            del self._images[index - len(self._fragments)]
            if not self._images and self._error == msg_dict(att.image_notice()):
                self._error = None
        else:
            return
        self._refresh_chips()

    @Slot(int)
    def openAttachment(self, index: int) -> None:
        """Opens a snippet or file chip in the snippet dialog (from the
        Context panel); images cannot be opened."""
        if 0 <= index < len(self._fragments) and self.inputEnabled:
            self.snippetRequested.emit(index)

    @Slot()
    def clearAttachments(self) -> None:
        """Removes every chip (the Context panel's "Remove all")."""
        if not self._fragments and not self._images:
            return
        self._fragments = []
        self._images = []
        if self._error == msg_dict(att.image_notice()):
            self._error = None
        self._refresh_chips()
