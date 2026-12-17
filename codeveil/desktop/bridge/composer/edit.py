"""Editing a sent message and forking a chat from one."""

from __future__ import annotations

from PySide6.QtCore import Slot

from ....ui_logic import compose
from ....ui_logic import failed_send

from .helpers import _box_text
from .signals import ComposerSignals


class EditMixin(ComposerSignals):
    """Part of ComposerBridge (see bridge.py)."""

    def _editing_here(self) -> bool:
        return self._editing is not None and self._editing["key"] == self._chat_key

    def _forking_here(self) -> bool:
        return self._fork is not None and bool(self._chat.get("draft")) \
            and self._fork.get("key") == self._chat_key

    def _message_number(self, turn: int) -> int:
        number = 0
        for item in (self._chat or {}).get("turns") or []:
            if item.get("role") == "message":
                number += 1
                if int(item.get("n") or 0) == turn:
                    return number
        return 0

    def _load_source(self, turn: int, done) -> None:
        """Reads message `turn` of the open chat (text and real snippets)."""
        chat_id = self._chat_id()
        service = self._service
        if not chat_id or service is None or turn < 1:
            return
        request = self._load_request
        key = self._chat_key

        def loaded(source):
            if request == self._load_request and key == self._chat_key:
                done(chat_id, dict(source or {}))

        self.ctx.tasks.run(lambda: service.message_source(chat_id, int(turn)), loaded,
                           self._set_error_from)

    def _fill_box(self, source: dict) -> None:
        """The box takes a message and its snippets (edit and fork)."""
        fragments = []
        for item in source.get("fragments") or []:
            code = str(item.get("code") or "")
            fragment = {"filename": str(item.get("filename") or ""),
                        "label": str(item.get("label") or ""), "code": code, "mode": "auto",
                        "variant": str(item.get("variant") or ""), "variant_auto": False,
                        "source": str(item.get("source") or "")}
            if fragment["source"]:
                fragment.update(full=code, **{"from": None, "to": None})
            fragments.append(fragment)
        self._fragments = fragments
        self._replace_text(str(source.get("text") or ""))
        self._refresh_chips()

    @Slot(int)
    def startEdit(self, turn: int) -> None:
        """Edit of sent message `turn`: its text and snippets go to the box
        and nothing is dropped yet. Sending replaces that message and drops
        everything after it; Cancel puts the box back as it was."""
        if self._busy() or self._archived() or self._chat.get("draft"):
            return
        number = self._message_number(int(turn))

        def done(_chat_id, source):
            if self._editing_here():
                backup_text, backup_fragments = self._editing["text"], self._editing["fragments"]
            else:
                backup_text, backup_fragments = self._text, list(self._fragments)
            self._editing = {"key": self._chat_key, "turn": int(turn), "number": number,
                             "text": backup_text, "fragments": backup_fragments}
            self._reviewed = None
            self._fill_box(source)
            self.stateChanged.emit()

        self._load_source(int(turn), done)

    @Slot()
    def cancelEdit(self) -> None:
        """Leaves the edit: the box gets back what it had before."""
        if not self._editing_here():
            self._editing = None
            return
        editing, self._editing = self._editing, None
        self._fragments = list(editing["fragments"])
        self._replace_text(editing["text"])
        self._reviewed = None
        self._refresh_chips()
        self.stateChanged.emit()

    @Slot(int)
    def startFork(self, turn: int) -> None:
        """Fork from sent message `turn`: a new draft chat with the history
        before that message, and the message and its snippets in the box.
        Nothing is saved until the first send (the chat then gets its own
        title)."""
        if self._busy() or self._chat.get("draft"):
            return
        title = str(self._chat.get("title") or "")

        def done(chat_id, source):
            app_state = self.ctx.app_state
            self._editing = None
            app_state.setOpenChatId("")
            self.ctx.events.chatOpened.emit("")
            self._fork = {"chat_id": chat_id, "before": int(turn), "title": title,
                          "key": self._chat_key}
            self._chat["fork"] = {"chat_id": chat_id, "before": int(turn)}
            self._fill_box(source)
            self.stateChanged.emit()
            self.ctx.events.forkStarted.emit(chat_id, int(turn))

        self._load_source(int(turn), done)

    @Slot()
    def cancelFork(self) -> None:
        """Leaves the fork draft and goes back to the chat it came from."""
        if not self._forking_here():
            return
        chat_id = self._fork["chat_id"]
        self._fork = None
        self._fragments = []
        self._replace_text("")
        self.ctx.app_state.setOpenChatId(chat_id)
        self.ctx.events.chatOpened.emit(chat_id)

    @Slot()
    def editFailed(self) -> None:
        """Edit of a failed send bubble: the bubble goes away and the message
        and the snippets are in the box again (kept if already there)."""
        record = self._failed.pop(self._chat_key, None)
        if record is not None:
            message = _box_text(record["snapshot"])
            if not failed_send.has_sent_text(self._text, message):
                self._replace_text(compose.restored_text(self._text, message))
            back = failed_send.missing_items(self._fragments, record["backup"])
            if back:
                self._fragments = back + self._fragments
                self._refresh_chips()
        self.ctx.events.failedSendDismissed.emit(self._chat_id())
