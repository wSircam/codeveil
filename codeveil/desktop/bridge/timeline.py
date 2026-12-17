"""Conversation of the open chat (timeline bridge).

Loads the chat view on a worker when a chat opens or changes, turns it into
plain rows for ``TimelineModel`` (markdown through
``codeveil.rendering.markdown`` only), shows the provisional bubble and the
live response while a send runs, follows the automatic title after the first
send and unarchives an archived chat.

QML reads: ``model``, ``chatId``, ``loading``, ``draft``, ``archived``,
``emptyKey``, ``loadError``, ``unarchiveError``, ``titleText`` / ``titleKey`` /
``titleTyping`` (the title with the typewriter effect, for the top bar) and ``animations``.
Slots: ``unarchive()``, ``copyText(text)``, ``safeHref(url)``,
``isExpanded(key)`` / ``setExpanded(key, open)`` and
``setBlockLanguage(turn, index, language, variant)`` (the "Language
[variant]" selector of an AI code block; its options are
``blockLanguages``).
"""

from __future__ import annotations

import sys
import time

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

from ..highlighter import CodeHighlighter
from ...rendering.markdown import blocks_from_segments, parse_markdown, safe_href, to_rich_text
from ...ui_logic import attachments as att
from ...ui_logic import compose, menu
from ...ui_logic.errors import error_display
from ...ui_logic.server_texts import match_server_text
from ..models.timeline import TimelineModel

TITLE_INTERVAL_MS = 1500
TITLE_ATTEMPTS = 60  # about 90 s
TYPING_STEP_MS = 35

# ---------------------------------------------------------------------------
# Pure helpers (no Qt objects)
# ---------------------------------------------------------------------------

def server_text(text) -> dict:
    """{"key", "params"} for a known fixed service text, else {"text"}."""
    found = match_server_text(text)
    if found is None:
        return {"text": "" if text is None else str(text)}
    return {"key": found[0], "params": found[1]}


def send_summary_view(summary) -> dict:
    """The "N new, N updated, N unchanged" line under a message; empty (so
    nothing is shown) when every count is 0, as in a message with no files."""
    if not summary:
        return {}
    view = server_text(summary)
    if view.get("key") == "server.sendSummary" and not any(view["params"].values()):
        return {}
    return view


def error_view(error, retryable: bool = True) -> dict:
    """What QML needs to show an error: the display message of
    ``ui_logic.errors.error_display`` ({"key", "params", "verbatim"?},
    translated by Msg.tr; provider messages stay verbatim) plus
    "retryable" (False hides Retry on a failed send bubble)."""
    view = dict(error_display(error) or {"key": "error.unknown", "params": {}})
    view["retryable"] = bool(retryable)
    return view


def code_part(segment, index: int, entries=None) -> dict:
    """A code part of a response: the code, raw tag and file name, the
    segment index (-1 when unknown: no language selector) and the block's
    language for the header (ui_logic.attachments.block_language_state)."""
    entries = entries if entries is not None else att.language_entries()
    state = att.block_language_state(segment, entries)
    return {"type": "code", "lang": str(segment.get("lang") or ""),
            "name": str(segment.get("name") or ""), "code": str(segment.get("code") or ""),
            "index": index, "language": state["language"], "variant": state["variant"],
            "source": state["source"], "auto": state["auto"], "unknown": state["unknown"]}


def sent_file_names(chat) -> tuple:
    """Names of the files the chat sent (real and display names), tinted in
    the answers' prose."""
    names = []
    for block in (chat or {}).get("blocks") or []:
        if block.get("deleted"):
            continue
        for name in (block.get("filename_real"),
                     att.display_name(block.get("filename_real"), block.get("label"))):
            if name and name not in names:
                names.append(str(name))
    return tuple(names)


def response_parts(turn, entries=None, tint=()) -> list:
    """Body of a response: consecutive non-code blocks joined into one rich
    text part (to_rich_text, never raw input) and code blocks apart. A code
    block carries its segment index (the position in the turn's segments,
    the key of set_block_language) and its language."""
    entries = entries if entries is not None else att.language_entries()
    if turn.get("segments") is not None:
        blocks = []
        for index, segment in enumerate(turn.get("segments") or []):
            if segment.get("type") == "code":
                blocks.append(dict(code_part(segment, index, entries), type="code_block"))
            else:
                blocks.extend(blocks_from_segments([segment]))
    else:
        blocks = parse_markdown(turn.get("text") or "")
    parts: list = []
    pending: list = []

    def flush() -> None:
        if pending:
            parts.append({"type": "rich", "html": to_rich_text(pending, tint)})
            pending.clear()

    for block in blocks:
        if block.get("type") == "code_block":
            flush()
            parts.append(dict(block, type="code"))
        else:
            pending.append(block)
    flush()
    return parts


# The status letter of a pull request file (screen only, never sent):
# Modified, Added, Deleted.
_SENT_STATUS = {("base", "head"): "M", ("head",): "A", ("base",): "D"}


def sent_files(labels) -> list:
    """The files of a sent message, one entry each: [{"name", "status"}].
    The base/ and head/ pieces of one pull request file share an entry
    (named without the side) with its status letter: M (both sides), A
    (only head), D (only base); any other label is its own entry with no
    status."""
    out, by_name = [], {}
    for label in labels or []:
        label = str(label)
        side, _, name = label.partition("/")
        if side not in ("base", "head") or not name:
            out.append({"name": label, "sides": []})
            continue
        entry = by_name.get(name)
        if entry is None:
            entry = by_name[name] = {"name": name, "sides": []}
            out.append(entry)
        if side not in entry["sides"]:
            entry["sides"].append(side)
    for entry in out:
        sides = tuple(sorted(entry.pop("sides"), key=("base", "head").index))
        entry["status"] = _SENT_STATUS.get(sides, "")
    return out


def pr_summary(files) -> dict:
    """The line under a pull request review message: how many files went
    (the server's new/updated count counts each side apart)."""
    return {"key": "timeline.prFiles", "params": {"count": len(files)}}


# Stages of a send in progress, shown under the pending message with the
# seconds since Enter: waiting for the first piece, then thinking (first
# reasoning piece) and writing (first text piece).
STAGES = ("waiting", "thinking", "writing")


def _seconds(ms: int) -> str:
    """Whole seconds of a duration in milliseconds, at least 1."""
    return str(max(1, int(round(ms / 1000.0))))


def timing_view(timing) -> dict:
    """The time note of a response ({key, params}, {} when unknown): the
    total and, for a streamed answer, when its first piece arrived."""
    if not isinstance(timing, dict) or not isinstance(timing.get("total_ms"), int):
        return {}
    total = _seconds(timing["total_ms"])
    first = timing.get("first_ms")
    if isinstance(first, int) and not isinstance(first, bool):
        return {"key": "timeline.timingFirst", "params": {"total": total,
                                                          "first": _seconds(first)}}
    return {"key": "timeline.timing", "params": {"total": total}}


def build_entries(chat, fragments=None) -> list:
    """Rows of TimelineModel for a ChatView. fragments: message turn n ->
    labels of the fragments sent with it."""
    entries = att.language_entries()
    tint = sent_file_names(chat)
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
                "parts": response_parts(turn, entries, tint),
                "text": str(turn.get("text") or ""),
                "timing": timing_view(turn.get("timing")),
            })
        else:
            summary = turn.get("summary") or ""
            labels = list((fragments or {}).get(n, []))
            files = sent_files(labels)
            pr = bool(turn.get("pr_review"))
            rows.append({
                "key": "t%d" % n, "kind": "message", "turn": n,
                "text": str(turn.get("text") or ""),
                "prReview": pr,
                "prLink": str(turn.get("pr_link") or ""),
                "summary": pr_summary(files) if pr and files else send_summary_view(summary),
                "fragments": labels,
                "files": files,
            })
    return rows


def load_view(service, chat_id: str):
    """Worker: the chat view and the fragment labels of each message turn
    (from the block versions: a version records the turn that sent it)."""
    chat = service.load_chat(chat_id)
    fragments: dict = {}
    for summary in chat.get("blocks") or []:
        block = service.block(chat_id, summary["block_id"])
        label = att.display_name(block.get("filename_real") or summary.get("filename_real"),
                                 block.get("label") or summary.get("label"))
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
        # Syntax highlighters of the code blocks, by id of their document.
        self._highlighters = {}
        self._model = TimelineModel(self)
        self._chat_id = ""
        self._chat = None
        self._loading = False
        self._load_error = {}
        self._unarchive_error = {}
        self._load_seq = 0
        self._turn_rows: list = []
        self._sending = False
        # Turn of the message an edit send replaces: while it runs, that
        # message and everything after it are hidden (0: no edit send).
        self._edit_from = 0
        # True while the open draft is a fork (its history is another chat's).
        self._forked = False
        # Composer key ("draft:N" / "chat:<id>") of the send whose rows are
        # shown; a draft's events only match the draft send that started here.
        self._send_key = None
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
            events.forkStarted.connect(self._on_fork_started)
            events.failedSendDismissed.connect(self._on_failed_dismissed)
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

    @Property("QVariant", notify=stateChanged)
    def unarchiveError(self):
        """Error of the last Unarchive ({} when none): shown next to the
        archived notice."""
        return self._unarchive_error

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
        """Shows a chat ("" is a new draft chat: opening it always starts
        an empty one, even over a draft whose first send is running; that
        send's rows and events belong to the draft left behind)."""
        chat_id = chat_id or ""
        if chat_id and chat_id == self._chat_id and self._chat is not None:
            self.reload()
            return
        self._chat_id = chat_id
        self._chat = None
        self._turn_rows = []
        self._load_error = {}
        self._unarchive_error = {}
        self._sending = False
        self._edit_from = 0
        self._forked = False
        self._send_key = None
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

        if self._unarchive_error:
            self._unarchive_error = {}
            self.stateChanged.emit()

        def done(_result):
            self.ctx.events.chatsChanged.emit()
            self.ctx.events.chatChanged.emit(chat_id)

        def failed(error):
            if chat_id != self._chat_id:
                return
            self._unarchive_error = error_view(error)
            self.stateChanged.emit()

        self.ctx.tasks.run(lambda: service.unarchive(chat_id), done, failed)

    @Slot(QObject, str, "QVariantMap")
    def highlightCode(self, text_document, language: str, colors) -> None:
        """Syntax colors on a code block (QQuickTextDocument of its TextEdit)
        for that language, with the theme colors by kind. Called again when
        the language or the theme changes: the old highlighter is dropped."""
        self.highlightMarked(text_document, language, colors, [])

    @Slot(QObject, str, "QVariantMap")
    def highlightLive(self, text_document, language: str, colors) -> None:
        """highlightCode for an editable field (the snippet dialog's code):
        the colors follow the typing."""
        self._highlight(text_document, language, colors, [], live=True)

    @Slot(QObject, str, "QVariantMap", "QVariantList")
    def highlightMarked(self, text_document, language: str, colors, marks) -> None:
        """highlightCode with extra spans [[start, length]] painted with the
        "leak" color over the syntax colors (the send preview's leaks)."""
        self._highlight(text_document, language, colors, marks)

    def _highlight(self, text_document, language: str, colors, marks, live: bool = False) -> None:
        if text_document is None:
            return
        document = text_document.textDocument()
        if document is None:
            return
        key = id(document)
        old = self._highlighters.pop(key, None)
        if old is not None:
            old.setDocument(None)
            old.deleteLater()
        else:
            # Forget the highlighter when its block goes away.
            document.destroyed.connect(lambda *_args, key=key: self._highlighters.pop(key, None))
        self._highlighters[key] = CodeHighlighter(document, language or "", dict(colors or {}),
                                                  [list(m) for m in marks or []], live=live)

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

    # -- AI code blocks: language per block ------------------------------------------
    @Property("QVariantMap", notify=stateChanged)
    def blockLanguages(self) -> dict:
        """Options of the "Language [variant]" selector of the AI code blocks
        of the open chat: {items: [{language, variant, label (Msg dict)}],
        dividers: [index]}: the chat's units, the other languages and
        variants, Plain text."""
        options = att.block_language_options((self._chat or {}).get("blocks"),
                                             att.language_entries())
        return {"items": [dict(item, label=item["label"].as_dict()) for item in options["items"]],
                "dividers": list(options["dividers"])}

    @Slot(int, int, str, str)
    def setBlockLanguage(self, turn: int, index: int, language: str, variant: str) -> None:
        """The user chose the language of an AI code block: the service
        stores the choice in the turn and restores the block again from the
        stored obfuscated text (no network). The block shows the returned
        segment right away; the chat is then reloaded (warnings included).
        A failure reloads the chat too, so the selector shows the stored
        choice again."""
        chat_id = self._chat_id
        service = getattr(self.ctx, "service", None)
        if not chat_id or service is None or index < 0:
            return

        def work():
            return service.set_block_language(chat_id, int(turn), int(index),
                                              str(language or ""), str(variant or ""))

        def done(result):
            if chat_id != self._chat_id:
                return
            self._apply_block(int(turn), int(index), result)
            self.reload()

        def failed(_error):
            if chat_id == self._chat_id:
                self.reload()

        self.ctx.tasks.run(work, done, failed)

    def _apply_block(self, turn: int, index: int, result) -> None:
        """Replaces the code part `index` of response `turn` with the
        segment returned by set_block_language ({ok, segment, warnings})."""
        segment = (result or {}).get("segment")
        if not isinstance(segment, dict):
            return
        key = "t%d" % turn
        position = self._model.index_of(key)
        if position < 0:
            return
        parts = []
        for part in self._model.rows[position].get("parts") or []:
            if part.get("type") == "code" and part.get("index") == index:
                part = code_part(dict(segment, type="code"), index)
            parts.append(part)
        self._model.update(key, parts=parts)

    # -- loading -------------------------------------------------------------------
    def _loaded(self, seq: int, chat_id: str, result: dict) -> None:
        if seq != self._load_seq or chat_id != self._chat_id:
            return
        chat = result["chat"]
        self._chat = chat
        self._load_error = {}
        self._loading = False
        self._turn_rows = build_entries(chat, result.get("fragments"))
        rows = self._visible_turn_rows()
        for row in self._model.rows:
            # A send still running keeps its provisional rows at the end; a
            # failed send keeps its bubble (Retry / Edit) until dismissed.
            if (self._sending and row.get("kind") in ("pending", "live")) or (
                    row.get("kind") == "pending" and row.get("status") == "failed"):
                rows.append(row)
        self._model.set_entries(rows)
        self._apply_title(chat)
        self.stateChanged.emit()

    def _visible_turn_rows(self) -> list:
        """The chat's rows, minus what an edit send in progress replaces."""
        if not (self._sending and self._edit_from):
            return list(self._turn_rows)
        return [row for row in self._turn_rows if int(row.get("turn") or 0) < self._edit_from]

    def _show_turn_rows(self) -> None:
        """Rows of the chat plus the provisional rows already shown."""
        extra = [row for row in self._model.rows if row.get("kind") in ("pending", "live")]
        self._model.set_entries(self._visible_turn_rows() + extra)

    def _on_fork_started(self, chat_id: str, before: int) -> None:
        """The open draft forks from chat `chat_id` at message `before`: it
        shows that chat's history before the message (read only)."""
        service = getattr(self.ctx, "service", None)
        if self._chat_id or service is None:
            return
        self._load_seq += 1
        seq = self._load_seq

        def loaded(result):
            if seq != self._load_seq or self._chat_id:
                return
            self._forked = True
            rows = build_entries(result["chat"], result.get("fragments"))
            self._turn_rows = [row for row in rows if int(row.get("turn") or 0) < int(before)]
            self._show_turn_rows()
            self.stateChanged.emit()
            self.chatShown.emit()

        self.ctx.tasks.run(lambda: load_view(service, chat_id), loaded, lambda _error: None)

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
    def _matches(self, chat_id: str, payload=None) -> bool:
        """Whether a send event is for the shown chat. A saved chat matches
        by id. A draft ("") also needs the composer key of the send
        (`send_key` in the payload) to be the one that started here: after
        "New chat" the old draft's send must not fill the new draft."""
        chat_id = chat_id or ""
        if chat_id != self._chat_id:
            return False
        if chat_id:
            return True
        key = payload.get("send_key") if isinstance(payload, dict) else None
        return key is None or key == self._send_key

    def _show_pending(self, text: str, fragments, pr_review: bool = False,
                      pr_link: str = "") -> None:
        self._sending = True
        self._model.remove("live")
        labels = [str(name) for name in fragments or []]
        row = {"key": "pending", "kind": "pending", "text": text or "", "prReview": pr_review,
               "prLink": pr_link if pr_review else "", "fragments": labels,
               "files": sent_files(labels), "status": "sending", "error": {},
               "stage": "waiting", "startedMs": time.time() * 1000.0}
        if not self._model.update("pending", **row):
            self._model.append(row)
        self.stateChanged.emit()

    def _on_send_started(self, chat_id: str) -> None:
        if self._matches(chat_id) and self._model.index_of("pending") < 0:
            self._show_pending("", [])

    def _on_send_started_with_text(self, chat_id: str, text: str, payload) -> None:
        """payload: {"fragments": [labels], "send_key": composer key} (a
        plain list of labels is accepted too). A send always starts from
        the chat open in the composer, so its key becomes the shown one."""
        if (chat_id or "") != self._chat_id:
            return
        edit_from = 0
        if isinstance(payload, dict):
            self._send_key = payload.get("send_key")
            fragments = payload.get("fragments") or []
            pr_review = bool(payload.get("prReview"))
            pr_link = str(payload.get("prLink") or "")
            edit_from = int(payload.get("editFrom") or 0)
        else:
            fragments = payload
            pr_review = False
            pr_link = ""
        self._show_pending(text, fragments, pr_review, pr_link)
        if edit_from:
            # An edit: the replaced message and what follows leave the view.
            self._edit_from = edit_from
            self._show_turn_rows()

    def _on_failed_dismissed(self, chat_id: str) -> None:
        position = self._model.index_of("pending")
        if (self._matches(chat_id) and position >= 0
                and self._model.rows[position].get("status") == "failed"):
            self._model.remove("pending")
            self.stateChanged.emit()

    def _on_live_event(self, chat_id: str, kind: str, data) -> None:
        if not self._matches(chat_id, data) or kind not in ("reasoning", "text", "stage"):
            return
        data = data if isinstance(data, dict) else {}
        if kind == "stage":
            stage = data.get("stage")
            if stage in STAGES:
                self._model.update("pending", status="answering", stage=stage)
            return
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
        if not (self._matches(chat_id, result) or (new_id and new_id == self._chat_id)):
            return
        self._sending = False
        edited = bool(self._edit_from)
        self._edit_from = 0
        if result.get("ok"):
            first = self._forked or not any(row.get("kind") == "message"
                                            for row in self._turn_rows)
            self._forked = False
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
        if edited:
            # The edit did not go out: the chat is as it was.
            self._show_turn_rows()
        error = result.get("error") if "error" in result else result
        if self._model.index_of("pending") < 0:
            self._show_pending("", [])
            self._sending = False
        retryable = result.get("retryable", True) is not False
        self._model.update("pending", status="failed", error=error_view(error, retryable))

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
