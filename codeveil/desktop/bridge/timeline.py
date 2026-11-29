"""Conversation of the open chat (timeline bridge).

Loads the chat view on a worker when a chat opens or changes, turns it into
plain rows for ``TimelineModel`` (markdown through
``codeveil.rendering.markdown`` only), shows the provisional bubble and the
live response while a send runs, follows the automatic title after the first
send and unarchives an archived chat.

QML reads: ``model``, ``chatId``, ``loading``, ``draft``, ``archived``,
``emptyKey``, ``loadError``, ``titleText`` / ``titleKey`` / ``titleTyping``
(the title with the typewriter effect, for the top bar) and ``animations``.
Slots: ``unarchive()``, ``copyText(text)``, ``safeHref(url)``,
``isExpanded(key)`` / ``setExpanded(key, open)``.
"""

from __future__ import annotations

import re
import sys

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

from ...rendering.markdown import blocks_from_segments, parse_markdown, safe_href, to_rich_text
from ...ui_logic import compose, menu
from ..models.timeline import TimelineModel

TITLE_INTERVAL_MS = 1500
TITLE_ATTEMPTS = 20  # about 30 s
TYPING_STEP_MS = 35

# Fixed English texts the service puts in views (port of the web serverText).
SERVER_TEXTS = (
    (r"^leak: original name in the output \(alias: (.+)\)$", "server.leakNameAlias", ("alias",)),
    (r"^leak: original name in the output$", "server.leakName", ()),
    (r"^leak: sensitive term in the output$", "server.leakTerm", ()),
    (r"^leak: URL in the output$", "server.leakUrl", ()),
    (r"^leak: email in the output$", "server.leakEmail", ()),
    (r"^leak: IP address in the output$", "server.leakIp", ()),
    (r"^leak: host name in the output$", "server.leakHost", ()),
    (r"^round-trip error: first differing token at position (\d+) \(type (.+)\)$",
     "server.roundtrip", ("position", "type")),
    (r"^warning: sequence of 8 or more digits$", "server.warnDigits", ()),
    (r"^warning: new names in the prompt \(new_in_prompt\)$", "server.warnNewInPrompt", ()),
    (r"^warning: plain words that match identifiers \(plain_words_matching\)$",
     "server.warnPlainWords", ()),
    (r"^warning: declared names kept by the allowlist \(declared_but_kept\)$",
     "server.warnDeclaredKept", ()),
    (r"^warning: strings with interpolation replaced whole$", "server.warnInterpolation", ()),
    (r"^(\d+) new, (\d+) updated, (\d+) unchanged$", "server.sendSummary",
     ("new", "updated", "unchanged")),
    (r"^(\d+) unchanged lines$", "server.unchangedLines", ("count",)),
    (r"^mentioned in response (\d+)$", "server.mentionedIn", ("number",)),
    (r"^mentioned in responses (.+) and (\d+)$", "server.mentionedInMany", ("list", "last")),
)
_SERVER_TEXTS = tuple((re.compile(pattern), key, names) for pattern, key, names in SERVER_TEXTS)


# ---------------------------------------------------------------------------
# Pure helpers (no Qt objects)
# ---------------------------------------------------------------------------

def server_text(text) -> dict:
    """{"key", "params"} for a known fixed service text, else {"text"}."""
    value = "" if text is None else str(text)
    for pattern, key, names in _SERVER_TEXTS:
        match = pattern.match(value)
        if match:
            params = {}
            for position, name in enumerate(names):
                raw = match.group(position + 1)
                params[name] = int(raw) if raw.isdigit() else raw
            return {"key": key, "params": params}
    return {"text": value}


def error_view(error) -> dict:
    """What QML needs to show an error: a dictionary key with params, the
    service's English message as fallback and, for provider errors, the
    provider message verbatim (never translated)."""
    error = error if isinstance(error, dict) else {}
    code = str(error.get("code") or "")
    message = str(error.get("message") or "")
    params = dict(error.get("params") or {})
    if code == "provider_error":
        status = error.get("status", params.get("status"))
        if status is None:
            return {"key": "error.providerNoStatus", "params": {}, "fallback": "",
                    "verbatim": message}
        return {"key": "error.provider", "params": {"status": status}, "fallback": "",
                "verbatim": message}
    return {"key": "errors." + code if code else "error.unknown", "params": params,
            "fallback": message, "verbatim": ""}


def response_parts(turn) -> list:
    """Body of a response: consecutive non-code blocks joined into one rich
    text part (to_rich_text, never raw input) and code blocks apart."""
    if turn.get("segments") is not None:
        blocks = blocks_from_segments(turn.get("segments") or [])
    else:
        blocks = parse_markdown(turn.get("text") or "")
    parts: list = []
    pending: list = []

    def flush() -> None:
        if pending:
            parts.append({"type": "rich", "html": to_rich_text(pending)})
            pending.clear()

    for block in blocks:
        if block.get("type") == "code_block":
            flush()
            parts.append({"type": "code", "lang": block.get("lang", ""),
                          "name": block.get("name", ""), "code": block.get("code", "")})
        else:
            pending.append(block)
    flush()
    return parts


def build_entries(chat, fragments=None) -> list:
    """Rows of TimelineModel for a ChatView. fragments: message turn n ->
    labels of the fragments sent with it."""
    rows = []
    responses = 0
    for turn in (chat or {}).get("turns") or []:
        n = int(turn.get("n") or 0)
        if turn.get("role") == "response":
            responses += 1
            rows.append({
                "key": "t%d" % n, "kind": "response", "turn": n, "number": responses,
                "modelName": str(turn.get("model") or ""),
                "reasoning": str(turn.get("reasoning") or ""),
                "notices": [server_text(text) for text in turn.get("warnings") or []],
                "parts": response_parts(turn),
            })
        else:
            summary = turn.get("summary") or ""
            rows.append({
                "key": "t%d" % n, "kind": "message", "turn": n,
                "text": str(turn.get("text") or ""),
                "summary": server_text(summary) if summary else {},
                "fragments": list((fragments or {}).get(n, [])),
            })
    return rows


def load_view(service, chat_id: str):
    """Worker: the chat view and the fragment labels of each message turn
    (from the block versions: a version records the turn that sent it)."""
    chat = service.load_chat(chat_id)
    fragments: dict = {}
    for summary in chat.get("blocks") or []:
        block = service.block(chat_id, summary["block_id"])
        label = block.get("label") or block.get("filename_real") or summary.get("label") or ""
        for version in block.get("versions") or []:
            names = fragments.setdefault(int(version.get("turn") or 0), [])
            if label and label not in names:
                names.append(label)
    return {"chat": chat, "fragments": fragments}


def animations_allowed() -> bool:
    """False when the OS asks for reduced motion (Windows: "Show animations
    in Windows" off). Elsewhere animations are allowed."""
    if sys.platform != "win32":
        return True
    try:
        import ctypes

        value = ctypes.c_int(1)
        # 0x1042 = SPI_GETCLIENTAREAANIMATION
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(value), 0):
            return bool(value.value)
    except Exception:  # noqa: BLE001 - cosmetic only
        pass
    return True


# ---------------------------------------------------------------------------
# Bridge
# ---------------------------------------------------------------------------

class TimelineBridge(QObject):
    """Conversation of the open chat (see the module docstring)."""

    chatIdChanged = Signal()
    stateChanged = Signal()
    titleChanged = Signal()
    # A new chat was shown: the view jumps to the end (no animation).
    chatShown = Signal()

    def __init__(self, ctx=None, parent=None):
        super().__init__(parent)
        # BridgeContext: service, tasks, app_state, events (None in shell tests).
        self.ctx = ctx
        self._model = TimelineModel(self)
        self._chat_id = ""
        self._chat = None
        self._loading = False
        self._load_error = {}
        self._load_seq = 0
        self._turn_rows: list = []
        self._sending = False
        self._expanded: dict = {}
        self._animations = animations_allowed()
        self._title_text = ""
        self._title_key = "chat.new"
        self._title_target = ""
        self._title_typing = False
        self._typing = QTimer(self)
        self._typing.setInterval(TYPING_STEP_MS)
        self._typing.timeout.connect(self._type_step)
        self._polls: dict = {}  # chat id -> attempts made
        self._poll_timers: dict = {}
        events = getattr(ctx, "events", None)
        if events is not None:
            events.chatOpened.connect(self.openChat)
            events.chatChanged.connect(self._on_chat_changed)
            events.chatDeleted.connect(self._on_chat_deleted)
            events.settingsChanged.connect(self._on_settings_changed)
            events.sendStarted.connect(self._on_send_started)
            events.sendStartedWithText.connect(self._on_send_started_with_text)
            events.liveEvent.connect(self._on_live_event)
            events.sendFinished.connect(self._on_send_finished)
        app_state = getattr(ctx, "app_state", None)
        if app_state is not None and app_state.openChatId:
            QTimer.singleShot(0, lambda: self.openChat(app_state.openChatId))

    # -- properties --------------------------------------------------------------
    @Property(QObject, constant=True)
    def model(self):
        return self._model

    @Property(str, notify=chatIdChanged)
    def chatId(self) -> str:
        return self._chat_id

    @Property(bool, notify=stateChanged)
    def loading(self) -> bool:
        return self._loading

    @Property(bool, notify=stateChanged)
    def draft(self) -> bool:
        return self._chat_id == ""

    @Property(bool, notify=stateChanged)
    def archived(self) -> bool:
        return bool(self._chat) and self._chat.get("status") == "archived"

    @Property(str, notify=stateChanged)
    def emptyKey(self) -> str:
        if self._chat_id == "":
            return menu.empty_timeline_key({"draft": True})
        return menu.empty_timeline_key(self._chat or {})

    @Property("QVariant", notify=stateChanged)
    def loadError(self):
        return self._load_error

    @Property(str, notify=titleChanged)
    def titleText(self) -> str:
        return self._title_text

    @Property(str, notify=titleChanged)
    def titleKey(self) -> str:
        return self._title_key

    @Property(bool, notify=titleChanged)
    def titleTyping(self) -> bool:
        return self._title_typing

    @Property(bool, constant=True)
    def animations(self) -> bool:
        return self._animations

    # -- slots for QML -------------------------------------------------------------
    @Slot(str)
    def openChat(self, chat_id: str) -> None:
        """Shows a chat ("" is the new draft chat)."""
        chat_id = chat_id or ""
        if chat_id == self._chat_id and (chat_id == "" or self._chat is not None):
            self.reload()
            return
        self._chat_id = chat_id
        self._chat = None
        self._turn_rows = []
        self._load_error = {}
        self._sending = False
        self._model.clear()
        self.chatIdChanged.emit()
        self._typing.stop()
        self._title_typing = False
        self._apply_title(None)
        if chat_id:
            self.reload()
        else:
            self._loading = False
            self.stateChanged.emit()
        self.chatShown.emit()

    @Slot()
    def reload(self) -> None:
        """Loads the open chat again on a worker (no-op for the draft)."""
        chat_id = self._chat_id
        service = getattr(self.ctx, "service", None)
        if not chat_id or service is None:
            return
        self._load_seq += 1
        seq = self._load_seq
        self._loading = True
        self.stateChanged.emit()
        self.ctx.tasks.run(
            lambda: load_view(service, chat_id),
            lambda result: self._loaded(seq, chat_id, result),
            lambda error: self._load_failed(seq, error),
        )

    @Slot()
    def unarchive(self) -> None:
        chat_id = self._chat_id
        service = getattr(self.ctx, "service", None)
        if not chat_id or service is None:
            return

        def done(_result):
            self.ctx.events.chatsChanged.emit()
            self.ctx.events.chatChanged.emit(chat_id)

        self.ctx.tasks.run(lambda: service.unarchive(chat_id), done,
                           lambda error: self._load_failed(self._load_seq, error))

    @Slot(str)
    def copyText(self, text: str) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text or "")

    @Slot(str, result=bool)
    def safeHref(self, url: str) -> bool:
        return safe_href(url)

    @Slot(str, result=bool)
    def isExpanded(self, key: str) -> bool:
        return bool(self._expanded.get(self._chat_id + "/" + key, False))

    @Slot(str, bool)
    def setExpanded(self, key: str, value: bool) -> None:
        self._expanded[self._chat_id + "/" + key] = bool(value)

    # -- loading -------------------------------------------------------------------
    def _loaded(self, seq: int, chat_id: str, result: dict) -> None:
        if seq != self._load_seq or chat_id != self._chat_id:
            return
        chat = result["chat"]
        self._chat = chat
        self._load_error = {}
        self._loading = False
        self._turn_rows = build_entries(chat, result.get("fragments"))
        rows = list(self._turn_rows)
        if self._sending:
            # A send is still running: keep its provisional rows at the end.
            rows += [row for row in self._model.rows if row.get("kind") in ("pending", "live")]
        self._model.set_entries(rows)
        self._apply_title(chat)
        self.stateChanged.emit()

    def _load_failed(self, seq: int, error) -> None:
        if seq != self._load_seq:
            return
        self._loading = False
        self._load_error = error_view(error)
        self.stateChanged.emit()

    def _on_chat_changed(self, chat_id: str) -> None:
        if chat_id and chat_id == self._chat_id:
            self.reload()

    def _on_chat_deleted(self, chat_id: str) -> None:
        if chat_id and chat_id == self._chat_id:
            self.openChat("")

    def _on_settings_changed(self) -> None:
        # Reasoning display (hidden or not) may have changed.
        if self._chat_id:
            self.reload()

    # -- live send -------------------------------------------------------------------
    def _matches(self, chat_id: str) -> bool:
        return (chat_id or "") == self._chat_id

    def _show_pending(self, text: str, fragments) -> None:
        self._sending = True
        self._model.remove("live")
        row = {"key": "pending", "kind": "pending", "text": text or "",
               "fragments": [str(name) for name in fragments or []], "status": "sending"}
        if not self._model.update("pending", **row):
            self._model.append(row)
        self.stateChanged.emit()

    def _on_send_started(self, chat_id: str) -> None:
        if self._matches(chat_id) and self._model.index_of("pending") < 0:
            self._show_pending("", [])

    def _on_send_started_with_text(self, chat_id: str, text: str, fragments) -> None:
        if self._matches(chat_id):
            self._show_pending(text, fragments)

    def _on_live_event(self, chat_id: str, kind: str, data) -> None:
        if not self._matches(chat_id) or kind not in ("reasoning", "text"):
            return
        data = data if isinstance(data, dict) else {}
        self._model.update("pending", status="answering")
        position = self._model.index_of("live")
        if position < 0:
            self._model.append({"key": "live", "kind": "live", "text": "", "reasoning": ""})
            position = self._model.index_of("live")
        row = self._model.rows[position]
        field = "reasoning" if kind == "reasoning" else "text"
        self._model.update("live", **{field: compose.apply_event(row.get(field, ""), data)})

    def _on_send_finished(self, chat_id: str, result) -> None:
        result = result if isinstance(result, dict) else {}
        new_id = str(result.get("chat_id") or chat_id or "")
        if not (self._matches(chat_id) or (new_id and new_id == self._chat_id)):
            return
        self._sending = False
        if result.get("ok"):
            first = not any(row.get("kind") == "message" for row in self._turn_rows)
            if new_id != self._chat_id:
                # The draft became a saved chat: keep the provisional rows
                # until the real turns arrive.
                self._chat_id = new_id
                self._chat = None
                self.chatIdChanged.emit()
            self.reload()
            if first and new_id:
                self._follow_title(new_id)
            return
        self._model.remove("live")
        error = result.get("error") if "error" in result else result
        if self._model.index_of("pending") < 0:
            self._show_pending("", [])
            self._sending = False
        self._model.update("pending", status="failed", error=error_view(error))

    # -- title -----------------------------------------------------------------------
    def _apply_title(self, chat) -> None:
        """Title of the open chat without animation (or the draft's)."""
        if self._title_typing:
            return
        title = menu.display_title(chat or {"draft": True})
        self._title_key = title.key or ""
        self._title_text = title.text if not title.key else ""
        self.titleChanged.emit()

    def _auto_title_on(self) -> bool:
        service = getattr(self.ctx, "service", None)
        config = getattr(service, "config", None)
        if config is None:
            return False
        from ...configuration.config import auto_title_enabled

        return bool(auto_title_enabled(config))

    def _follow_title(self, chat_id: str) -> None:
        if chat_id in self._polls or not self._auto_title_on():
            return
        self._polls[chat_id] = 0
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(TITLE_INTERVAL_MS)
        timer.timeout.connect(lambda: self._poll_title(chat_id))
        self._poll_timers[chat_id] = timer
        timer.start()

    def _stop_poll(self, chat_id: str) -> None:
        self._polls.pop(chat_id, None)
        timer = self._poll_timers.pop(chat_id, None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()

    def _poll_title(self, chat_id: str) -> None:
        service = getattr(self.ctx, "service", None)
        if chat_id not in self._polls or service is None:
            return
        self._polls[chat_id] += 1
        self.ctx.tasks.run(lambda: service.chat_title(chat_id),
                           lambda data: self._title_polled(chat_id, data),
                           lambda _error: self._stop_poll(chat_id))

    def _title_polled(self, chat_id: str, data: dict) -> None:
        if chat_id not in self._polls:
            return
        if data.get("title_auto"):
            if self._polls[chat_id] < TITLE_ATTEMPTS:
                self._poll_timers[chat_id].start()
            else:
                self._stop_poll(chat_id)
            return
        self._stop_poll(chat_id)
        title = str(data.get("title") or "")
        if self._chat is not None and self._chat.get("id") == chat_id:
            self._chat = dict(self._chat, title=title, title_auto=False)
        self.ctx.events.chatsChanged.emit()
        if chat_id == self._chat_id and title:
            self._type_title(title)

    def _type_title(self, title: str) -> None:
        self._title_key = ""
        if not self._animations:
            self._title_text = title
            self._title_typing = False
            self.titleChanged.emit()
            return
        self._title_target = title
        self._title_text = ""
        self._title_typing = True
        self.titleChanged.emit()
        self._typing.start()

    def _type_step(self) -> None:
        target = self._title_target
        self._title_text = target[:len(self._title_text) + 1]
        if len(self._title_text) >= len(target):
            self._typing.stop()
            self._title_typing = False
        self.titleChanged.emit()
