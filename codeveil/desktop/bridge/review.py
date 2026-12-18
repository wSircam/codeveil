"""Preview before sending and last send review (right panel)."""

from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtGui import QGuiApplication

from ...ui_logic import compose, menu
from ...ui_logic.server_texts import match_server_text

def server_text(text: Any) -> dict:
    """A report text as {text, key, params}: when the text is a known fixed
    server text, `key`/`params` say how to translate it; otherwise `key` is
    empty and `text` is shown as is (serverText)."""
    value = "" if text is None else str(text)
    found = match_server_text(value)
    if found is None:
        return {"text": value, "key": "", "params": {}}
    return {"text": value, "key": found[0], "params": found[1]}


def _list_section(title_key: str, items, translate=False) -> Optional[dict]:
    """A collapsible list (collapsibleList): hidden when empty. Items are
    {text, key, params}; key is only set when `translate` is on (warnings)."""
    if not items:
        return None
    shaped = [server_text(item) if translate else
              {"text": str(item), "key": "", "params": {}} for item in items]
    return {"titleKey": title_key, "count": len(shaped), "items": shaped}


def shape_review(report) -> Optional[dict]:
    """Data shaping of web renderReview: None for "no send yet", else
    {errors, aliasList, stringsTotal, stringsInterpolated, lists, kept}."""
    if not report:
        return None
    counts = report.get("counts") or {}
    alias_parts = ["%s %s" % (counts[kind], kind) for kind in sorted(counts)]
    lists = [
        _list_section("review.newInPrompt", report.get("new_in_prompt")),
        _list_section("review.plainWords", report.get("plain_words_matching")),
        _list_section("review.declaredKept", report.get("declared_but_kept")),
        _list_section("review.warnings", report.get("warnings"), translate=True),
    ]
    kept = report.get("kept") or {}
    return {
        "errors": [server_text(item) for item in (report.get("errors") or [])],
        "aliasList": ", ".join(alias_parts),
        "stringsTotal": report.get("strings_total", 0),
        "stringsInterpolated": report.get("strings_interpolated", 0),
        "lists": [section for section in lists if section],
        "kept": [{"category": category, "text": ", ".join(kept[category] or [])}
                 for category in sorted(kept)],
    }


def shape_segments(data, spots=None, title_key: str = "preview.segmentNew",
                   focus=None) -> list:
    """compose.preview_segments with the title as a key and the char count.
    spots (from compose.leak_spots) gives each segment with leaks its text
    cut at the leaks, so QML can highlight them ([] means plain text), and
    how many leaks it holds: a box with leaks opens by itself. A file box
    also carries its name (real name and alias), alias, real name, side,
    folder and sideKey: the i18n key of its side for people ("Before" /
    "After", or "New" / "Removed" when the file has only one side). focus:
    [(real name, label)] of the files whose boxes open (asked from the
    Files tab)."""
    out = []
    spots = spots or {}
    parts = spots.get("parts") or {}
    counts = spots.get("counts") or {}
    for segment in compose.preview_segments(data, title_key):
        text = segment["text"]
        key = segment["key"]
        item = {"key": key, "titleKey": segment["title"].key, "text": text,
                "open": segment["open"] or key in parts, "chars": len(text),
                "parts": parts.get(key, []), "leaks": counts.get(key, 0),
                "name": "", "alias": "", "real": "", "side": "", "folder": "",
                "sideKey": "", "language": "", "sideTexts": [], "labels": []}
        info = segment.get("file")
        if info:
            item.update(name=info["name"], alias=info["alias"], real=info["real"],
                        side=info["side"], folder=info["folder"],
                        language=info.get("language", ""),
                        sideTexts=[dict(s) for s in info.get("sides") or []],
                        labels=[str(label) for label in info.get("labels") or []])
            wanted = [list(f) for f in focus or []]
            if any([info["real"], label] in wanted for label in info.get("labels") or []):
                item["open"] = True
                item["focused"] = True
        out.append(item)
    _set_side_keys(out)
    return out


_SIDE_KEYS = {("base", True): "context.sideBase", ("head", True): "context.sideHead",
              ("base", False): "context.sideRemoved", ("head", False): "context.sideAdded",
              ("both", False): "context.sideChanged"}


def _set_side_keys(items) -> None:
    """sideKey of each pull request file box: "modified" for a box
    that holds both sides, before/after when the same file (real name and
    folder) has its sides in two boxes, else new/removed."""
    sides = {}
    for item in items:
        if item["side"]:
            sides.setdefault((item["real"], item["folder"]), set()).add(item["side"])
    for item in items:
        if item["side"]:
            both = len(sides[(item["real"], item["folder"])] - {"both"}) == 2
            item["sideKey"] = _SIDE_KEYS.get((item["side"], both), "")


def shape_sent_segments(last) -> list:
    """The boxed parts of a send that already went out (Review tab): the
    same segments as the preview, the message box titled as the message
    sent. last: {system, messages, layout?}; [] when there are no messages."""
    last = last or {}
    messages = [dict(m) for m in last.get("messages") or []]
    if not messages:
        return []
    data = {"system": last.get("system") or "", "messages": messages,
            "layout": [dict(p) for p in last.get("layout") or []]}
    return shape_segments(data, title_key="review.segmentSent")


def shape_leaks(found) -> list:
    """The leaks of compose.leak_spots for the preview list: kind as an
    i18n key, and per segment its title key (or the file name, for a
    file box), the line numbers as text and how many more lines there are."""
    out = []
    for item in found:
        out.append({
            "kindKey": "preview.leakKind." + item["kind"],
            "value": item["value"],
            "places": [{"titleKey": place["title"].key,
                        "name": place.get("name", ""),
                        "lines": ", ".join(str(line) for line in place["lines"]),
                        "count": len(place["lines"]) + place["more"],
                        "more": place["more"]}
                       for place in item["places"]],
        })
    return out


def focused_segments(data, focus) -> list:
    """The file boxes of a preview that hold the files of `focus`
    [(real name, label)], leaks marked: how one pull request file of the
    Files tab will travel (its compare dialog's "How it will be sent")."""
    spots = compose.leak_spots(compose.preview_segments(data), data.get("leaks"))
    return [item for item in shape_segments(data, spots, focus=focus) if item.get("focused")]


def shape_preview(data, focus=None) -> dict:
    """What the preview card shows for a PreviewResult."""
    report = data.get("report") or {}
    spots = compose.leak_spots(compose.preview_segments(data), data.get("leaks"))
    return {
        "error": data.get("error"),
        "blocking": bool(data.get("blocking")),
        "hasErrors": bool(report.get("errors")),
        "text": data.get("markdown") or "",
        "segments": shape_segments(data, spots, focus=focus),
        "leaks": shape_leaks(spots["leaks"]),
        "report": shape_review(report),
    }


class ReviewBridge(QObject):
    """Preview before sending and last send review (right panel).

    previewVisible / preview / riskAccepted / canSend
    drive the preview card; lastReview drives the "Last send review" card.
    The composer fires events.previewReady; sending is done by the composer
    (composer.sendReviewed), this bridge only holds the preview state.
    """

    previewVisibleChanged = Signal()
    previewChanged = Signal()
    riskAcceptedChanged = Signal()
    lastReviewChanged = Signal()
    lastSentChanged = Signal()

    def __init__(self, ctx=None, parent=None):
        super().__init__(parent)
        # BridgeContext: service, tasks, app_state, events (None in shell tests).
        self.ctx = ctx
        self._visible = False
        self._preview: dict = {}
        self._risk = False
        self._last_review: Optional[dict] = None
        # Reviews kept in memory per chat id (a preview or a send that did not
        # go out); they win over the saved one of the last send.
        self._memory: dict = {}
        # Chat ids whose review in memory comes from a preview: it describes
        # the box as it was then, so it goes when the box changes.
        self._from_preview: set = set()
        self._chat_token = 0
        # The last message of the open chat as it was sent (obfuscated).
        self._last_sent = ""
        # The whole request of that send (header and history), rebuilt.
        self._last_prompt = ""
        # That request in boxed parts (shape_sent_segments).
        self._last_segments: list = []
        self._sent_token = 0
        if ctx is not None:
            events = ctx.events
            events.previewReady.connect(self.showPreview)
            events.chatOpened.connect(self._on_chat_opened)
            events.chatChanged.connect(self._on_chat_changed)
            events.sendStarted.connect(lambda _id: self.hidePreview())
            events.sendFinished.connect(self._on_send_finished)
            events.sendPreviewed.connect(self._on_send_previewed)
            # A fork draft shows the last send of the chat it comes from.
            events.forkStarted.connect(lambda chat_id, _before: self._load_last_sent(chat_id))
            # The composer drops its reviewed payload when settings or the
            # open chat change: the preview's Send would do nothing then.
            events.settingsChanged.connect(self.hidePreview)

    # -- properties -------------------------------------------------------------------
    @Property(bool, notify=previewVisibleChanged)
    def previewVisible(self) -> bool:
        return self._visible

    @Property(bool, notify=previewVisibleChanged)
    def hasPreview(self) -> bool:
        return self._visible

    @Property("QVariantMap", notify=previewChanged)
    def preview(self) -> dict:
        return self._preview

    def _get_risk(self) -> bool:
        return self._risk

    def _set_risk(self, value: bool) -> None:
        if bool(value) != self._risk:
            self._risk = bool(value)
            self.riskAcceptedChanged.emit()

    riskAccepted = Property(bool, _get_risk, _set_risk, notify=riskAcceptedChanged)

    @Property(bool, notify=riskAcceptedChanged)
    def canSend(self) -> bool:
        if not self._visible or self._preview.get("blocking"):
            return False
        return not self._preview.get("hasErrors") or self._risk

    @Property(str, notify=lastSentChanged)
    def lastSent(self) -> str:
        """Obfuscated text of the last message sent in the open chat ("" before
        the first send): always visible in the Review tab."""
        return self._last_sent

    @Property(str, notify=lastSentChanged)
    def lastPrompt(self) -> str:
        """The whole request of the last send (header, earlier messages and
        answers, and the last message), obfuscated; "" before the first send."""
        return self._last_prompt

    @Property("QVariantList", notify=lastSentChanged)
    def lastSegments(self) -> list:
        """The last send in the preview's boxed parts (header, previous
        messages, the message sent); [] before the first send."""
        return self._last_segments

    @Slot()
    def copyLastSent(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if self._last_sent and clipboard is not None:
            clipboard.setText(self._last_sent)

    @Slot()
    def copyLastPrompt(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if self._last_prompt and clipboard is not None:
            clipboard.setText(self._last_prompt)

    @Property("QVariant", notify=lastReviewChanged)
    def lastReview(self):
        return self._last_review

    # -- slots ------------------------------------------------------------------------
    @Slot("QVariant")
    def showPreview(self, result) -> None:
        """Shows a PreviewResult (also remembered as the chat's review).
        `chat_id` in the result (the composer sets it) is the chat it was
        made for: a preview of a chat that is no longer open is only
        remembered for that chat, never shown over another one."""
        result = dict(result or {})
        open_id = self._open_chat_id()
        chat_id = str(result.get("chat_id") or "") if "chat_id" in result else open_id
        report = result.get("report")
        if chat_id != open_id:
            if report and chat_id:
                self._memory[chat_id] = report
                self._from_preview.add(chat_id)
            return
        self._preview = shape_preview(result, result.get("focus"))
        self._risk = False
        if report:
            self._memory[chat_id] = report
            self._from_preview.add(chat_id)
            self._set_last_review(shape_review(report))
        self._visible = True
        if self.ctx is not None:
            self.ctx.app_state.showContext("review")
        self.previewChanged.emit()
        self.riskAcceptedChanged.emit()
        self.previewVisibleChanged.emit()

    @Slot()
    def contentChanged(self) -> None:
        """The message or its snippets changed: the preview no longer shows
        what would be sent, so it closes, and the review it left (its leaks)
        goes too; the review of the last real send comes back."""
        self.hidePreview()
        open_id = self._open_chat_id()
        if open_id in self._from_preview:
            self._from_preview.discard(open_id)
            self._memory.pop(open_id, None)
            self._load_review(open_id)

    @Slot()
    def hidePreview(self) -> None:
        if self._visible:
            self._visible = False
            self.previewVisibleChanged.emit()
            self.riskAcceptedChanged.emit()

    @Slot(bool)
    def setRiskAccepted(self, value: bool) -> None:
        self._set_risk(value)

    @Slot()
    def copyText(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._preview.get("text", ""))

    @Slot(float, float, float, result=int)
    def clampPanelWidth(self, width: float, window_width: float, side_width: float = 0) -> int:
        """The right panel width the handle may set: up to the window less
        the side menu and a tenth for the chat (menu.clamp_panel_width)."""
        return menu.clamp_panel_width(width, window_width, side_width)

    @Slot(float, float, result=int)
    def panelWidthMax(self, window_width: float, side_width: float) -> int:
        return menu.panel_width_max(window_width, side_width)

    # -- internals --------------------------------------------------------------------
    def _open_chat_id(self) -> str:
        return self.ctx.app_state.openChatId if self.ctx is not None else ""

    def _set_last_review(self, shaped) -> None:
        self._last_review = shaped
        self.lastReviewChanged.emit()

    def _on_chat_opened(self, chat_id: str) -> None:
        self.hidePreview()
        if not chat_id:
            # A new chat starts empty: nothing of the draft left behind
            # (its preview or a failed send of it) is its review.
            self._memory.pop("", None)
            self._from_preview.discard("")
        self._load_review(chat_id)
        self._load_last_sent(chat_id)

    def _on_chat_changed(self, chat_id: str) -> None:
        if chat_id == self._open_chat_id():
            self.hidePreview()
            self._load_review(chat_id)
            self._load_last_sent(chat_id)

    def _set_last_sent(self, text: str, prompt: str = "", segments=None) -> None:
        segments = segments or []
        if (text != self._last_sent or prompt != self._last_prompt
                or segments != self._last_segments):
            self._last_sent = text
            self._last_prompt = prompt
            self._last_segments = segments
            self.lastSentChanged.emit()

    def _on_send_previewed(self, chat_id: str, result) -> None:
        """A send started: show what it carries now, not after the answer."""
        if (chat_id or "") != (self._open_chat_id() or ""):
            return
        result = dict(result or {})
        messages = [dict(m) for m in result.get("messages") or []]
        users = [m for m in messages if m.get("role") == "user"]
        if not users:
            return
        # A load started before this send must not overwrite it.
        self._sent_token += 1
        # "markdown" is the whole request as the preview renders it.
        self._set_last_sent(str(users[-1].get("content") or ""), str(result.get("markdown") or ""),
                            shape_sent_segments(result))

    def _load_last_sent(self, chat_id: str) -> None:
        self._sent_token += 1
        token = self._sent_token
        if not chat_id or chat_id == "new" or self.ctx is None or self.ctx.service is None:
            self._set_last_sent("")
            return
        service = self.ctx.service

        def on_ok(last):
            if token == self._sent_token:
                last = last or {}
                self._set_last_sent(str(last.get("text") or ""), str(last.get("prompt") or ""),
                                    shape_sent_segments(last))

        def on_error(_error):
            if token == self._sent_token:
                self._set_last_sent("")

        language = str(getattr(self.ctx.app_state, "language", "") or "") or None
        self.ctx.tasks.run(lambda: service.last_sent(chat_id, language), on_ok, on_error)

    def _on_send_finished(self, chat_id: str, result) -> None:
        result = dict(result or {})
        key = chat_id or self._open_chat_id()
        self._from_preview.discard(key)
        if result.get("ok"):
            self._memory.pop(key, None)
            self._memory.pop("", None)
        elif result.get("report"):
            self._memory[key] = result["report"]
            if key == self._open_chat_id():
                self._set_last_review(shape_review(result["report"]))
                # Nothing went out: the last send shown is again the real
                # one, not the message shown when this send started.
                if key:
                    self._load_last_sent(key)
                else:
                    self._set_last_sent("")
            return
        if key == self._open_chat_id() and key:
            self._load_review(key)
            self._load_last_sent(key)

    def _load_review(self, chat_id: str) -> None:
        self._chat_token += 1
        token = self._chat_token
        if not chat_id or chat_id == "new":
            self._set_last_review(shape_review(self._memory.get(chat_id or "")))
            return
        if chat_id in self._memory:
            self._set_last_review(shape_review(self._memory[chat_id]))
            return
        if self.ctx is None or self.ctx.service is None:
            return
        service = self.ctx.service

        def on_ok(chat):
            if token == self._chat_token:
                self._set_last_review(shape_review(chat.get("last_review")))

        def on_error(_error):
            if token == self._chat_token:
                self._set_last_review(None)

        self.ctx.tasks.run(lambda: service.load_chat(chat_id), on_ok, on_error)
