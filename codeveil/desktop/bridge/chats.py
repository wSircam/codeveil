"""Chat list and chat actions (new, open, rename, archive, delete, context view).

Exposed to QML as ``chats``:

- ``model`` / ``archivedModel``: the active and the archived chats.
- ``current``: the open chat as a plain map (see ``chat_context``).
- ``menuView``: "list" or "context" (the two exclusive side menu views).
- ``block``: slots to read the versions of a chat fragment.

Every service call that touches the disk runs on the task runner. After an
action the bridge emits the matching ``events`` signal so the other screens
refresh.
"""

from __future__ import annotations

import re

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

from ...ui_logic import compose as compose_rules
from ...ui_logic import menu as menu_rules
from ..models.chat_list import ChatListModel

TITLE_INTERVAL_MS = 1500
TITLE_ATTEMPTS = 60
TIME_REFRESH_MS = 60_000

_MENTIONED_ONE = re.compile(r"^mentioned in response (\d+)$")
_MENTIONED_MANY = re.compile(r"^mentioned in responses (.+) and (\d+)$")


def place_view(text: str) -> dict:
    """A place of a NEW_ name: {"key", "params"} for the server's English
    "mentioned in ..." texts, {"text"} for a file name."""
    text = str(text)
    one = _MENTIONED_ONE.match(text)
    if one:
        return {"key": "server.mentionedIn", "params": {"number": one.group(1)}}
    many = _MENTIONED_MANY.match(text)
    if many:
        return {"key": "server.mentionedInMany",
                "params": {"list": many.group(1), "last": many.group(2)}}
    return {"text": text}


def profile_label(profile_id: str, profiles) -> str:
    """Short visible name of a profile ("Android (Kotlin + XML)" -> "Android")."""
    name = menu_rules.profile_name(profile_id, profiles)
    return menu_rules.profile_short_name(name)


def list_rows(chats, profiles) -> tuple:
    """(active rows, archived rows, empty key) for the two list models."""
    built = menu_rules.build_chat_list(chats)

    def row(chat):
        title = menu_rules.display_title(chat)
        return {
            "chatId": chat.get("id") or "",
            "title": title.text,
            "isNew": title.key == "chat.new",
            "profile": profile_label(chat.get("profile"), profiles),
            "archived": menu_rules.is_archived(chat),
            "updatedAt": chat.get("updated") or "",
            "archivedAt": chat.get("archived_at") or "",
        }

    return ([row(c) for c in built.active], [row(c) for c in built.archived],
            built.empty_key or "")


def chat_context(view, profiles) -> dict:
    """Plain map of the open chat for the top bar and the context view.

    ``view`` is a ChatView of the service, or None for the draft chat.
    """
    if view is None:
        return {
            "chatId": "", "isDraft": True, "isArchived": False, "title": "",
            "isNew": True, "profile": "", "goal": "", "titleEditable": False,
            "menuItems": [], "blocks": [], "newPending": [], "newNamed": [],
        }
    chat = dict(view)
    title = menu_rules.display_title(chat)
    return {
        "chatId": chat["id"],
        "isDraft": False,
        "isArchived": menu_rules.is_archived(chat),
        "title": title.text,
        "isNew": title.key == "chat.new",
        "profile": profile_label(chat.get("profile"), profiles),
        "goal": chat.get("goal") or "",
        "titleEditable": menu_rules.title_editable(chat),
        "menuItems": [
            {"id": item.id, "labelKey": item.label.key, "danger": item.danger}
            for item in menu_rules.chat_menu_items(chat)
        ],
        "blocks": [
            {"blockId": block["block_id"], "name": menu_rules.fragment_label(block),
             "version": block.get("version", 1)}
            for block in menu_rules.context_blocks(chat)
        ],
        "newPending": [
            {"name": name, "places": [place_view(p) for p in places]}
            for name, places in (chat.get("new_pending") or {}).items()
        ],
        "newNamed": [
            {"name": name, "real": real}
            for name, real in (chat.get("new_named") or {}).items()
        ],
    }


class ChatsBridge(QObject):
    """Chat list, open chat context and chat actions."""

    listChanged = Signal()
    currentChanged = Signal()
    menuViewChanged = Signal()
    archivedExpandedChanged = Signal()
    # An action failed: (action name, {code, message, params}).
    actionFailed = Signal(str, "QVariant")
    # An action finished well: action name ("edit", "archive", "unarchive", "delete", "resolveNew").
    actionDone = Signal(str)
    # Versions of a fragment: BlockView dict, or the error of loading it.
    blockLoaded = Signal("QVariant")
    blockFailed = Signal("QVariant")

    def __init__(self, ctx=None, parent=None):
        super().__init__(parent)
        # BridgeContext: service, tasks, app_state, events (None in shell tests).
        self.ctx = ctx
        self._model = ChatListModel(self)
        self._archived_model = ChatListModel(self)
        self._empty_key = ""
        self._profiles: list = []
        self._view = None  # ChatView of the open chat (None: draft or not loaded)
        self._current = chat_context(None, [])
        self._requested_view = "list"
        self._menu_view = "list"
        self._archived_expanded = False  # remembered for the session only
        self._list_token = 0
        self._load_token = 0
        self._title_polls: set = set()

        self._clock = QTimer(self)
        self._clock.setInterval(TIME_REFRESH_MS)
        self._clock.timeout.connect(self._tick)
        self._clock.start()

        if ctx is not None:
            ctx.events.chatsChanged.connect(self.refresh)
            ctx.events.chatChanged.connect(self._on_chat_changed)
            ctx.events.chatDeleted.connect(self._on_chat_deleted)
            ctx.events.sendFinished.connect(self._on_send_finished)
            ctx.app_state.openChatIdChanged.connect(self._on_open_chat_id)
            if ctx.service is not None:
                QTimer.singleShot(0, self.refresh)
                QTimer.singleShot(0, self._load_current)

    # -- properties -------------------------------------------------------------
    @Property(QObject, constant=True)
    def model(self):
        return self._model

    @Property(QObject, constant=True)
    def archivedModel(self):
        return self._archived_model

    @Property(int, notify=listChanged)
    def archivedCount(self) -> int:
        return self._archived_model.rowCount()

    @Property(str, notify=listChanged)
    def emptyKey(self) -> str:
        return self._empty_key

    @Property("QVariantMap", notify=currentChanged)
    def current(self) -> dict:
        return self._current

    @Property(str, notify=menuViewChanged)
    def menuView(self) -> str:
        return self._menu_view

    def _get_archived_expanded(self) -> bool:
        return self._archived_expanded

    def _set_archived_expanded(self, value: bool) -> None:
        if bool(value) != self._archived_expanded:
            self._archived_expanded = bool(value)
            self.archivedExpandedChanged.emit()

    archivedExpanded = Property(
        bool, _get_archived_expanded, _set_archived_expanded, notify=archivedExpandedChanged)

    # -- helpers ------------------------------------------------------------------
    @property
    def _open_id(self) -> str:
        return self.ctx.app_state.openChatId if self.ctx is not None else ""

    def _run(self, fn, on_ok=None, on_error=None) -> None:
        if self.ctx is None or self.ctx.service is None:
            return
        self.ctx.tasks.run(fn, on_ok, on_error)

    def _fail(self, action: str):
        return lambda error: self.actionFailed.emit(action, error)

    def _set_menu_view(self) -> None:
        chat = self._current if not self._current.get("isDraft") else {"draft": True}
        view = menu_rules.menu_view_for(chat or None, self._requested_view)
        if view != self._menu_view:
            self._menu_view = view
            self.menuViewChanged.emit()

    def _set_current(self, view) -> None:
        self._view = view
        self._current = chat_context(view, self._profiles)
        self.currentChanged.emit()
        self._set_menu_view()

    # -- list ---------------------------------------------------------------------
    @Slot()
    def refresh(self) -> None:
        """Reloads the chat list (and the profile names). list_chats also runs
        the hourly maintenance, so this stays off the GUI thread."""
        service = self.ctx.service if self.ctx is not None else None
        if service is None:
            return
        self._list_token += 1
        token = self._list_token

        def work():
            return service.list_chats(), service.config_json().get("profiles") or []

        def done(result):
            if token != self._list_token:
                return
            chats, profiles = result
            self._apply_list(chats, profiles)

        self._run(work, done, lambda error: None)

    def _apply_list(self, chats, profiles) -> None:
        profiles_changed = profiles != self._profiles
        self._profiles = profiles
        active, archived, empty = list_rows(chats, profiles)
        self._model.set_rows(active)
        self._archived_model.set_rows(archived)
        self._empty_key = empty
        self.listChanged.emit()
        if profiles_changed and self._view is not None:
            self._set_current(self._view)
        for chat in chats:
            if chat.get("title_auto") and chat.get("title") == menu_rules.NEW_CHAT_TITLE:
                self._follow_title(chat.get("id"))

    def _tick(self) -> None:
        self._model.refresh_times()

    # -- open chat ------------------------------------------------------------------
    def _on_open_chat_id(self) -> None:
        self._load_current()

    def _load_current(self) -> None:
        chat_id = self._open_id
        self._load_token += 1
        token = self._load_token
        if not chat_id:
            self._requested_view = "list"
            self._set_current(None)
            return
        service = self.ctx.service if self.ctx is not None else None
        if service is None:
            return

        def done(view):
            if token == self._load_token and view["id"] == self._open_id:
                self._set_current(view)
                if view.get("title_auto") and view.get("title") == menu_rules.NEW_CHAT_TITLE:
                    self._follow_title(view["id"])

        def failed(error):
            if token == self._load_token:
                self.actionFailed.emit("load", error)

        self._run(lambda: service.load_chat(chat_id), done, failed)

    def _on_chat_changed(self, chat_id: str) -> None:
        self.refresh()
        if chat_id and chat_id == self._open_id:
            self._load_current()

    def _on_chat_deleted(self, chat_id: str) -> None:
        self.refresh()
        if chat_id and chat_id == self._open_id:
            self._open_draft()

    def _on_send_finished(self, chat_id: str, _result) -> None:
        if chat_id:
            self._follow_title(chat_id)
        self.refresh()
        if chat_id and chat_id == self._open_id:
            self._load_current()

    def _open_draft(self) -> None:
        self.ctx.app_state.setOpenChatId("")
        self.ctx.events.chatOpened.emit("")

    @Slot()
    def newChat(self) -> None:
        """Opens an empty draft chat (it is saved on its first send)."""
        if self.ctx is None:
            return
        self._requested_view = "list"
        self._open_draft()
        self._set_menu_view()

    @Slot(str)
    def openChat(self, chat_id: str) -> None:
        """Opens a chat; the side menu then shows its context."""
        if self.ctx is None:
            return
        self._requested_view = "context"
        if chat_id == self._open_id:
            self._set_menu_view()
        self.ctx.app_state.setOpenChatId(chat_id)
        self.ctx.events.chatOpened.emit(chat_id)

    @Slot()
    def showList(self) -> None:
        self._requested_view = "list"
        self._set_menu_view()

    @Slot()
    def showContext(self) -> None:
        self._requested_view = "context"
        self._set_menu_view()

    # -- automatic title ---------------------------------------------------------------
    def _auto_title_on(self) -> bool:
        service = self.ctx.service if self.ctx is not None else None
        return compose_rules.auto_title_on(getattr(service, "config", None))

    def _follow_title(self, chat_id) -> None:
        """Polls the automatic title of a chat (once per chat at a time)."""
        if not chat_id or chat_id in self._title_polls or not self._auto_title_on():
            return
        if self.ctx is None or self.ctx.service is None:
            return
        self._title_polls.add(chat_id)
        QTimer.singleShot(TITLE_INTERVAL_MS, lambda: self._poll_title(chat_id, 1))

    def _poll_title(self, chat_id: str, attempt: int) -> None:
        service = self.ctx.service

        def done(data):
            if data.get("title_auto") and attempt < TITLE_ATTEMPTS:
                QTimer.singleShot(TITLE_INTERVAL_MS, lambda: self._poll_title(chat_id, attempt + 1))
                return
            self._title_polls.discard(chat_id)
            if not data.get("title_auto"):
                self.refresh()
                if chat_id == self._open_id:
                    self._load_current()

        def failed(_error):
            self._title_polls.discard(chat_id)

        self._run(lambda: service.chat_title(chat_id), done, failed)

    # -- actions on the open chat -------------------------------------------------------
    def _after_edit(self, action: str, chat_id: str):
        def done(_result):
            self.actionDone.emit(action)
            self.ctx.events.chatChanged.emit(chat_id)
            self.ctx.events.chatsChanged.emit()
        return done

    @Slot(str)
    def rename(self, title: str) -> None:
        """Renames the open chat (keeps its goal). An empty name is ignored."""
        title = (title or "").strip()
        chat_id = self._open_id
        if not title or not chat_id or not self._current.get("titleEditable"):
            return
        if title == self._current.get("title"):
            return
        self.edit(title, self._current.get("goal", ""))

    @Slot(str, str)
    def edit(self, title: str, goal: str) -> None:
        """Name and goal of the open chat (EditChatDialog)."""
        chat_id = self._open_id
        if not chat_id or self.ctx is None or self.ctx.service is None:
            return
        service = self.ctx.service
        data = {"title": (title or "").strip(), "goal": goal or ""}
        self._run(lambda: service.edit_chat(chat_id, data),
                  self._after_edit("edit", chat_id), self._fail("edit"))

    @Slot()
    def archive(self) -> None:
        self._set_archived(True)

    @Slot()
    def unarchive(self) -> None:
        self._set_archived(False)

    def _set_archived(self, archive: bool) -> None:
        chat_id = self._open_id
        if not chat_id or self.ctx is None or self.ctx.service is None:
            return
        service = self.ctx.service
        action = "archive" if archive else "unarchive"
        call = service.archive if archive else service.unarchive
        self._run(lambda: call(chat_id), self._after_edit(action, chat_id), self._fail(action))

    @Slot(result="QVariant")
    def deleteText(self) -> dict:
        """Msg {key, params} of the delete confirmation for the open chat."""
        summary = {"title": (self._view or {}).get("title") or ""}
        return menu_rules.delete_dialog_text(summary).as_dict()

    @Slot()
    def deleteChat(self) -> None:
        """Deletes the open chat, then opens a new draft."""
        chat_id = self._open_id
        if not chat_id or self.ctx is None or self.ctx.service is None:
            return
        service = self.ctx.service

        def done(_result):
            self.actionDone.emit("delete")
            self._open_draft()
            self.ctx.events.chatDeleted.emit(chat_id)
            self.ctx.events.chatsChanged.emit()

        self._run(lambda: service.delete_chat(chat_id), done, self._fail("delete"))

    # -- NEW_ names -----------------------------------------------------------------------
    @Slot(str, str)
    def resolveNew(self, name: str, real_name: str) -> None:
        """Gives a pending NEW_ name its real name."""
        self._resolve({"name": name, "real_name": (real_name or "").strip()})

    @Slot(str)
    def ignoreNew(self, name: str) -> None:
        """Removes a pending NEW_ name from the list without naming it."""
        self._resolve({"name": name})

    def _resolve(self, data: dict) -> None:
        chat_id = self._open_id
        if not chat_id or self.ctx is None or self.ctx.service is None:
            return
        service = self.ctx.service
        self._run(lambda: service.resolve_new(chat_id, data),
                  self._after_edit("resolveNew", chat_id), self._fail("resolveNew"))

    # -- fragments ----------------------------------------------------------------------------
    @Slot(str)
    def loadBlock(self, block_id: str) -> None:
        """Loads the versions of a fragment of the open chat (BlockVersionsDialog)."""
        chat_id = self._open_id
        if not chat_id or self.ctx is None or self.ctx.service is None:
            return
        service = self.ctx.service
        self._run(lambda: service.block(chat_id, block_id),
                  lambda view: self.blockLoaded.emit(view),
                  lambda error: self.blockFailed.emit(error))

    @Slot("QVariant", str, result="QVariantList")
    def blockLines(self, version, view: str) -> list:
        """Lines of a fragment version in a view ("code", "changes" or "sent"):
        [{kind, text, count}]. A skipped stretch has count (unchanged lines)."""
        lines = compose_rules.view_lines(dict(version or {}), view)
        out = []
        for line in lines:
            item = {"kind": line["kind"], "text": line["text"], "count": 0}
            if line["kind"] == "skip":
                digits = re.match(r"\d+", line.get("server_text", ""))
                item["count"] = int(digits.group()) if digits else 0
            out.append(item)
        return out

    @Slot("QVariant", str, result=str)
    def blockViewText(self, version, view: str) -> str:
        """Text of the current fragment view, for the Copy button."""
        return compose_rules.view_text(dict(version or {}), view)

    @Slot(str)
    def copyText(self, text: str) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
