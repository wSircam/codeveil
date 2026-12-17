"""Review (preview), the review gate, send, retry and what happens
after a send: the box is cleared, restored or kept."""

from __future__ import annotations

from PySide6.QtCore import Property, Slot

from ....chat import review_gate
from ....errors import ErrorCode
from ....ui_logic import attachments as att
from ....ui_logic import compose
from ....ui_logic import failed_send
from ....ui_logic.errors import error_display, is_retryable
from ....ui_logic.messages import msg

from .helpers import msg_dict, run_long, _box_text
from .signals import ComposerSignals


# Property notify signals.
reviewGateChanged = ComposerSignals.reviewGateChanged


class SendMixin(ComposerSignals):
    """Part of ComposerBridge (see bridge.py)."""

    def _set_error_from(self, error) -> None:
        self._set_error(error_display(error))

    def _can_write(self) -> bool:
        """Checks done before Review or Send; False with the reason shown."""
        if self._config is None or self._service is None:
            return False
        if self._archived():
            self._set_error_msg(msg("chat.archivedUnarchiveFirst"))
            return False
        if self._blocked():
            return False
        notice = att.has_something_to_send(self._text, self._fragments, self._images)
        if notice is not None:
            self._set_error_msg(notice)
            return False
        return True

    def _snapshot(self) -> dict:
        """What a send carries: the message and the snippet payload (base
        name, label, code, mode only), for the open chat. box_text is the
        text of the box itself (with a pull request it differs from the
        message: _pr_message)."""
        chosen = self._chosen() or {"provider": None, "model": None}
        chat = self._chat
        pr = self._pr_message()
        return {
            "key": self._chat_key,
            "chat_id": self._chat_id(chat),
            "draft": compose.draft_data(chat),
            "message": pr[0] if pr else self._text,
            "box_text": self._text,
            "pr_review": {"note": pr[1], "link": pr[2]} if pr else None,
            "fragments": att.fragments_payload(self._fragments),
            "provider": chosen["provider"],
            "model": chosen["model"],
            # The system instructions follow the UI language of the moment
            # the turn was reviewed or sent: a reviewed send keeps it.
            "language": self._ui_language(),
            "edit_from": self._editing["turn"] if self._editing_here() else 0,
        }

    def _ui_language(self) -> str:
        if self.ctx is not None and self.ctx.app_state is not None:
            return str(self.ctx.app_state.language or "")
        return ""

    @staticmethod
    def _body(snapshot: dict, force: bool = False) -> dict:
        """Service body of a snapshot. A forced send carries the errors of
        the review the user accepted: the service only forces those."""
        body = {
            "message": snapshot["message"],
            "fragments": [dict(f) for f in snapshot["fragments"]],
            "provider": snapshot["provider"],
            "model": snapshot["model"],
        }
        if force:
            body["force"] = True
            body["reviewed_errors"] = list(snapshot.get("reviewed_errors") or [])
            body["reviewed_findings"] = list(snapshot.get("reviewed_findings") or [])
        if snapshot.get("language"):
            body["language"] = snapshot["language"]
        if snapshot.get("pr_review"):
            body["pr_review"] = dict(snapshot["pr_review"])
        if snapshot.get("edit_from"):
            body["edit_from"] = int(snapshot["edit_from"])
        body.update(snapshot["draft"])
        return body

    def _send_payload(self, snapshot: dict, data=None) -> dict:
        """Event payload of a send: `send_key` tells the timeline which
        composer chat (draft included) the send belongs to."""
        payload = dict(data or {})
        payload["send_key"] = snapshot["key"]
        return payload

    @Slot(int)
    def reviewFile(self, index: int) -> None:
        """Preview of the next send with the boxes of attachment `index` open
        (both sides of a pull request file): see it obfuscated, as it will
        travel (Files tab)."""
        self._review_focus = [[str(self._fragments[i].get("filename") or ""),
                               str(self._fragments[i].get("label") or "")]
                              for i in self._pair_indexes(index)] or None
        self.review()
        if not self._reviewing:
            # Nothing started (or a pull request is being read first): the
            # next preview opens no box by itself.
            self._review_focus = None

    @Slot()
    def review(self) -> None:
        """Preview of what would be sent (Ctrl+Enter, eye button). The
        result goes to the right panel through events.previewReady."""
        if self._reviewing or not self.canSend:
            return
        self._notice = None
        found = self._pr_link()
        if found is not None:
            self._fetch_pr(found, self.review)
            return
        self._error = None
        if not self._can_write():
            self.stateChanged.emit()
            return
        snapshot = self._snapshot()
        body = self._body(snapshot)
        service = self._service
        chat_id = snapshot["chat_id"]
        if chat_id:
            work = lambda: service.preview(chat_id, body)  # noqa: E731
        else:
            work = lambda: service.draft_preview(body)  # noqa: E731
        self._reviewing = True
        self._reviewed = None
        self.stateChanged.emit()
        request = self._load_request
        focus, self._review_focus = self._review_focus, None

        def done(result):
            self._reviewing = False
            if snapshot["key"] != self._chat_key or request != self._load_request:
                # Another chat (or a new draft) is open now: this preview
                # is not what the open chat would send.
                self.stateChanged.emit()
                return
            result = dict(result or {})
            snapshot["reviewed_errors"] = [
                str(item) for item in (result.get("report") or {}).get("errors") or []]
            snapshot["reviewed_findings"] = [str(item) for item in result.get("findings") or []]
            self._reviewed = snapshot
            self.stateChanged.emit()
            result["chat_id"] = chat_id
            if focus:
                result["focus"] = focus
            self.ctx.events.previewReady.emit(result)
            self.ctx.app_state.showContext("review")

        def failed(error):
            self._reviewing = False
            if snapshot["key"] == self._chat_key:
                self._set_error_from(error)
            else:
                self.stateChanged.emit()

        self.ctx.tasks.run(work, done, failed)

    @Slot()
    def send(self) -> None:
        """Direct send (round button, Enter): no preview. A message that is
        only a pull request link is read first (_fetch_pr)."""
        if not self.canSend:
            return
        self._notice = None
        found = self._pr_link()
        if found is not None:
            self._fetch_pr(found, self.send)
            return
        self._error = None
        if not self._can_write():
            self.stateChanged.emit()
            return
        offer = self._code_offer(self._text)
        if offer:
            # Code in the message travels with the prose rules only (strings,
            # comments and plain names as they are): never a direct send. The
            # Review shows what goes and the box offers the snippet again.
            self.review()
            self._notice = msg_dict(msg("compose.codeInMessage"))
            self.stateChanged.emit()
            self.codeFound.emit(offer)
            return
        self._start_send(self._snapshot(), False)

    def _gate(self) -> dict:
        service = self._service
        home = getattr(service, "home", None)
        if home is None:
            return {"sends": 0, "required": review_gate.REQUIRED, "remaining": 0,
                    "always": False, "locked": False}
        return review_gate.load(home)

    @Property("QVariantMap", notify=reviewGateChanged)
    def reviewGate(self) -> dict:
        """{sends, required, remaining, always, locked}: while `always`, the
        send button and Enter open the Review first (sendOrReview)."""
        return self._gate()

    @Slot(bool)
    def setAlwaysReview(self, always: bool) -> None:
        home = getattr(self._service, "home", None)
        if home is not None:
            review_gate.set_always(home, bool(always))
            self.reviewGateChanged.emit()

    @Slot()
    def sendOrReview(self) -> None:
        """Send button and Enter: a direct send, or the Review first while
        "Always review before sending" is on (always on for the first
        sends that obfuscate something)."""
        if self._gate()["always"]:
            self.review()
        else:
            self.send()

    def _count_for_gate(self, snapshot: dict, result: dict) -> None:
        home = getattr(self._service, "home", None)
        if home is None or not review_gate.obfuscated_something(snapshot, result):
            return
        if review_gate.load(home)["locked"]:
            review_gate.record_send(home)
            self.reviewGateChanged.emit()

    @Slot(bool)
    def sendReviewed(self, risk_accepted: bool) -> None:
        """Sends the payload of the last review (right panel). risk_accepted
        forces the send despite the leaks the review showed (only those:
        the service rejects a forced send that now finds anything else)."""
        snapshot = self._reviewed
        if snapshot is None or snapshot["key"] != self._chat_key:
            self._reviewed = None
            return
        self._start_send(snapshot, bool(risk_accepted))

    def _start_send(self, snapshot: dict, force: bool, taken_back=None) -> None:
        """`taken_back`: for a Retry, the snippets that were already taken
        out of the box (the box is not cleared again)."""
        key = snapshot["key"]
        if key in self._sending or self._service is None:
            return
        if not self._has_models():
            self._set_error_msg(msg("send.noModels"))
            return
        chat_id = snapshot["chat_id"]
        body = self._body(snapshot, force)
        service = self._service
        live = compose.is_live_model(self._config, {"provider": snapshot["provider"],
                                                    "model": snapshot["model"]})
        snapshot["force"] = force
        self._failed.pop(key, None)
        self._sending.add(key)
        self._reviewed = None
        # The message is on its way: the edit / fork bar (and its Cancel)
        # goes away now. A failed send brings it back (_send_failed).
        if self._editing is not None and self._editing["key"] == key:
            snapshot["editing_state"], self._editing = self._editing, None
        if self._fork is not None and self._fork.get("key") == key:
            snapshot["fork_state"], self._fork = self._fork, None
        self._error = None
        if taken_back is None:
            self._clear_box(snapshot)
        else:
            snapshot["cleared"] = True
            snapshot["snippets_backup"] = taken_back
            self._last_send = snapshot
        events = self.ctx.events
        events.sendStarted.emit(chat_id)
        pr = snapshot.get("pr_review")
        started = {"fragments": [att.display_name(f.get("filename"), f.get("label"))
                                 for f in snapshot["fragments"]]}
        if pr:
            started["prReview"] = True
            started["prLink"] = str(pr.get("link") or "")
        if snapshot.get("edit_from"):
            started["editFrom"] = int(snapshot["edit_from"])
        events.sendStartedWithText.emit(
            chat_id, pr["note"] if pr else snapshot["message"],
            self._send_payload(snapshot, started))
        self.stateChanged.emit()
        live_error = []

        if chat_id:
            def work(on_event=None):
                return service.send(chat_id, body, on_event)
        else:
            def work(on_event=None):
                return service.draft_send(body, on_event)

        def on_event(kind, data):
            if kind == "error":
                live_error.append((data or {}).get("error"))
            events.liveEvent.emit(chat_id, kind, self._send_payload(snapshot, data))

        def done(result):
            self._sending.discard(key)
            if result is None:
                error = live_error[-1] if live_error else None
                shown = error_display(error) if error else msg_dict(msg("live.cut"))
                if error is None:
                    error = {"code": ErrorCode.PROVIDER_STREAM_CUT,
                             "message": "the live response ended without a result"}
                result = {"ok": False, "report": None, "error": error, "provider": "",
                          "model": "", "response": None, "tokens": None, "chat_id": None}
                self._send_failed(snapshot, shown)
            elif result.get("ok"):
                self._send_ok(snapshot, result)
            else:
                retryable = self._send_rejected(snapshot, result, force)
                # The failed bubble (timeline) offers Retry only when it can help.
                result = dict(result, retryable=retryable)
            events.sendFinished.emit(chat_id, self._send_payload(snapshot, result))
            self.stateChanged.emit()

        def failed(error):
            self._sending.discard(key)
            self._send_failed(snapshot, error_display(error))
            events.sendFinished.emit(chat_id, self._send_payload(snapshot, {
                "ok": False, "report": None, "error": error, "provider": "", "model": "",
                "response": None, "tokens": None, "chat_id": None}))
            self.stateChanged.emit()

        run_long(self.ctx.tasks, work, done, failed, on_event if live else None)
        self._preview_sent(chat_id, body)

    def _preview_sent(self, chat_id: str, body: dict) -> None:
        """Builds what the send that just started carries (a preview of the
        same body, read only) so the Review tab shows it at once instead of
        after the answer. A failed preview is ignored: the send's own result
        refreshes the tab anyway."""
        service = self._service
        body = {key: value for key, value in body.items() if key not in ("force", "risk_accepted")}
        if chat_id:
            work = lambda: service.preview(chat_id, body)  # noqa: E731
        else:
            work = lambda: service.draft_preview(body)  # noqa: E731
        events = self.ctx.events
        self.ctx.tasks.run(work, lambda result: events.sendPreviewed.emit(chat_id, result),
                           lambda _error: None)

    @Slot()
    def retryFailed(self) -> None:
        """Retry of a failed send bubble: the same message, snippets and
        model go out again (live streaming included). What the failed send
        put back in the box is taken out first, so nothing is sent twice."""
        key = self._chat_key
        record = self._failed.get(key)
        if record is None or key in self._sending or self._service is None:
            return
        if not record.get("retryable", True):
            return
        if self._archived():
            self._set_error_msg(msg("chat.archivedUnarchiveFirst"))
            return
        if self._blocked():
            return
        if not self._has_models():
            self._set_error_msg(msg("send.noModels"))
            return
        del self._failed[key]
        snapshot = failed_send.resend_snapshot(record)
        taken = []
        if record["snapshot"].get("cleared") and record["snapshot"].get("restored") is False:
            # The failure happened while another chat was open: nothing was
            # put back in this box, the snippets are only in the record.
            taken = list(record["backup"])
        elif record["snapshot"].get("cleared"):
            text = failed_send.strip_sent_text(self._text, _box_text(snapshot))
            if text != self._text:
                self._replace_text(text)
            taken = [f for f in self._fragments if any(f is b for b in record["backup"])]
            self._fragments = failed_send.without_items(self._fragments, taken)
            self._refresh_chips()
        # Never forced again: a retry is composed and scanned anew, and the
        # user only accepted the leaks of the review they saw. If it finds
        # leaks it is rejected and the user reviews again.
        self._start_send(snapshot, False, taken_back=taken)

    def _clear_box(self, snapshot: dict) -> None:
        """When sending, the message is already in the timeline: the box
        and the snippets are free. A backup is kept to restore them. A
        reviewed send whose chat is no longer open leaves the box alone."""
        snapshot["cleared"] = snapshot["key"] == self._chat_key
        snapshot["snippets_backup"] = []
        if not snapshot["cleared"]:
            return
        snapshot["snippets_backup"] = self._fragments
        self._fragments = []
        if self._text == _box_text(snapshot):
            self._replace_text("")
        self._last_send = snapshot
        self._refresh_chips()

    def _still_open(self, snapshot: dict) -> bool:
        """True if the chat of a send is the one in the box now. A draft
        send whose draft was replaced by a new empty draft still counts:
        the failed draft left nothing on disk, so its text has nowhere else
        to go back to."""
        if snapshot["key"] == self._chat_key:
            return True
        return snapshot["key"].startswith("draft:") and bool(self._chat.get("draft"))

    def _restore(self, snapshot: dict) -> None:
        """The message and the snippets of a send that did not go out come
        back to the box: nothing is lost. Only while its chat is still the
        open one: the box of another chat never gets them. Otherwise they
        stay in the failed record (self._failed) and the bubble's Edit or
        Retry takes them from there when the chat is opened again."""
        if not snapshot.get("cleared"):
            return
        if not self._still_open(snapshot):
            snapshot["restored"] = False
            return
        snapshot["restored"] = True
        self._replace_text(compose.restored_text(self._text, _box_text(snapshot)))
        backup = snapshot.pop("snippets_backup", None) or []
        if backup:
            self._fragments = backup + self._fragments
        self._last_send = None
        self._refresh_chips()

    def _send_failed(self, snapshot: dict, error, retryable: bool = True) -> None:
        # Retry / Edit work from this record; the box got the content back.
        self._failed[snapshot["key"]] = {
            "snapshot": snapshot,
            "backup": list(snapshot.get("snippets_backup") or []),
            "retryable": bool(retryable),
        }
        open_now = self._still_open(snapshot)
        if snapshot.get("editing_state") and self._editing is None:
            self._editing = snapshot["editing_state"]
        if snapshot.get("fork_state") and self._fork is None:
            self._fork = snapshot["fork_state"]
        self._restore(snapshot)
        if open_now:
            self._set_error(error)
        else:
            # Another chat is open: its composer does not show this error
            # (the failed bubble of that chat does).
            self.stateChanged.emit()

    def _send_rejected(self, snapshot: dict, result: dict, force: bool) -> bool:
        """The service did not send (leaks, round-trip, provider error).
        Returns whether Retry can help: a send rejected for leaks would be
        rejected again, only Edit is offered then."""
        report = result.get("report") or {}
        error = error_display(result.get("error"))
        # A forced send rejected for leaks found something the user did not
        # review (the service dropped the force): only Edit / a new review.
        leaks = (result.get("error") or {}).get("code") == ErrorCode.LEAKS_DETECTED
        retryable = is_retryable(report, force and not leaks)
        if not retryable:
            reason = error or msg_dict(msg("send.leaksDetected"))
            self._send_failed(snapshot, {"key": "send.leaks", "params": {"error": reason}},
                              retryable=False)
        else:
            self._send_failed(snapshot, error or msg_dict(msg("send.notSent")))
        return retryable

    def _send_ok(self, snapshot: dict, result: dict) -> None:
        self._last_send = None
        self._count_for_gate(snapshot, result)
        if snapshot.get("edit_from") and self._editing is not None \
                and self._editing["key"] == snapshot["key"]:
            self._editing = None
        if self._fork is not None and self._fork.get("key") == snapshot["key"]:
            self._fork = None
        events = self.ctx.events
        app_state = self.ctx.app_state
        chat_id = snapshot["chat_id"]
        if not chat_id:
            new_id = result.get("chat_id") or ""
            still_open = bool(new_id) and self._chat_key == snapshot["key"]
            if still_open:
                app_state.setOpenChatId(new_id)
            events.chatsChanged.emit()
            if still_open:
                events.chatOpened.emit(new_id)
            return
        events.chatsChanged.emit()
        events.chatChanged.emit(chat_id)
