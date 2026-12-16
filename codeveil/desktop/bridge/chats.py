"""Chat list and chat actions (new, open, rename, archive, delete, context view).

Exposed to QML as ``chats``:

- ``model`` / ``archivedModel``: the active and the archived chats.
- ``current``: the open chat as a plain map (see ``chat_context``).
- ``menuView``: "list" or "context" (the two exclusive side menu views).
- ``section``: the list shown in the side menu: "chats", "archived", or ""
  for the section entries (remembered across restarts).
- ``block``: slots to read the versions of a chat fragment.

Every service call that touches the disk runs on the task runner. After an
action the bridge emits the matching ``events`` signal so the other screens
refresh.
"""

from __future__ import annotations

import re

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

from ...errors import AppError, ErrorCode
from ...ui_logic import attachments as attachment_rules
from ...ui_logic import compose as compose_rules
from ...ui_logic import menu as menu_rules
from ...ui_logic import new_names as new_names_rules
from ...ui_logic import tokens as token_rules
from ..models.chat_list import ChatListModel
from .tasks import error_dict

TIME_REFRESH_MS = 60_000
# Lists of the side menu (sections); "" shows the entries.
SECTIONS = ("chats", "archived")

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


def new_groups_view(chat) -> list:
    """Pending NEW_ names grouped for the Names tab, with the places as
    place_view maps: [{group, count, files: [{place, names: [{name, kind,
    also}]}]}]."""
    groups = new_names_rules.group_new_names(
        chat.get("new_pending") or {}, chat.get("blocks") or [], chat.get("new_kinds") or {})
    for group in groups:
        for entry in group["files"]:
            entry["place"] = place_view(entry["place"])
            for name in entry["names"]:
                name["also"] = [place_view(place) for place in name["also"]]
    return groups


def usage_view(summary) -> dict:
    """Usage section rows with the figures formatted: {rows: [{name, calls,
    input, output, total, share}], total: {...}, since}. share: the row's
    tokens against the biggest row (0..1, for the bars)."""
    summary = summary or {}
    models = list(summary.get("models") or [])
    biggest = max([m["input"] + m["output"] for m in models] or [0])

    def figures(item):
        whole = int(item.get("input", 0)) + int(item.get("output", 0))
        return {"calls": int(item.get("calls", 0)),
                "input": token_rules.format_thousands(item.get("input", 0)),
                "output": token_rules.format_thousands(item.get("output", 0)),
                "total": token_rules.format_thousands(whole),
                "share": (whole / biggest) if biggest else 0.0}

    rows = []
    for item in models:
        name = " / ".join(part for part in (item.get("provider"), item.get("model")) if part)
        rows.append(dict(figures(item), name=name))
    def periods(items):
        # Bars against the biggest period of the same list.
        items = list(items or [])
        top = max([int(i.get("input", 0)) + int(i.get("output", 0)) for i in items] or [0])
        out = []
        for item in items:
            row = figures(item)
            whole = int(item.get("input", 0)) + int(item.get("output", 0))
            row["share"] = (whole / top) if top else 0.0
            row["name"] = str(item.get("period") or "")
            out.append(row)
        return out

    return {"rows": rows, "total": figures(summary.get("total") or {}),
            "since": str(summary.get("since") or "")[:10],
            "days": periods(summary.get("days")), "months": periods(summary.get("months"))}


def list_rows(chats) -> tuple:
    """(active rows, archived rows, empty key) for the two list models."""
    built = menu_rules.build_chat_list(chats)

    def row(chat):
        title = menu_rules.display_title(chat)
        return {
            "chatId": chat.get("id") or "",
            "title": title.text,
            "isNew": title.key == "chat.new",
            "archived": menu_rules.is_archived(chat),
            "updatedAt": chat.get("updated") or "",
            "archivedAt": chat.get("archived_at") or "",
        }

    return ([row(c) for c in built.active], [row(c) for c in built.archived],
            built.empty_key or "")


def menu_items_view(chat) -> list:
    """Actions of a chat "..." menu as plain maps: [{id, labelKey, danger}]."""
    return [
        {"id": item.id, "labelKey": item.label.key, "danger": item.danger}
        for item in menu_rules.chat_menu_items(chat)
    ]


def sent_pr_files(shown, blocks) -> list:
    """Sent pull request pieces of the Files tab, one entry per file:
    {"name": folder/name, "sides": ["base", "head"] (or one side),
    "items": [block view + "side"]} with the base before the head. The
    blocks of one changed file share the folder/name key
    (attachment_rules.pr_pairs)."""
    pairs = attachment_rules.pr_pairs(
        [{"label": b.get("label"), "filename": b.get("filename_real"), "source": b.get("source")}
         for b in shown])
    files = {}
    for pair, view in zip(pairs, blocks):
        if not pair["pair"]:
            continue
        entry = files.setdefault(pair["pair"], {"name": pair["pair"].lstrip("/"),
                                                "sides": pair["sides"], "items": []})
        entry["items"].append(dict(view, side=pair["side"]))
    for entry in files.values():
        entry["items"].sort(key=lambda item: ("base", "head").index(item["side"]))
    return list(files.values())


def pair_view(base, head) -> dict:
    """Both sides of a sent pull request file (two block views, either
    None) for the compare window: {name (folder/file, no side), alias,
    language, versions: [{n, message, base: {code, sent, filename} or
    None, head: ...}]} with one entry per send that changed a side, each
    side as it stood then (its latest version up to that send)."""
    sides = {"base": base, "head": head}
    first = base or head or {}
    folder = str(first.get("label") or "").partition("/")[2]
    filename = str(first.get("filename_real") or "")
    turns = sorted({v["turn"] for view in sides.values() if view for v in view["versions"]})
    versions = []
    for index, turn in enumerate(turns):
        entry = {"n": index + 1, "message": 0, "base": None, "head": None}
        for side, view in sides.items():
            if not view:
                continue
            upto = [v for v in view["versions"] if v["turn"] <= turn]
            if not upto:
                continue
            version = upto[-1]
            entry[side] = {"code": version["code"], "sent": version["sent"],
                           "filename": str(view.get("filename_real") or "")}
            if version["turn"] == turn:
                entry["message"] = version.get("message", 0)
        versions.append(entry)
    return {"name": (folder + "/" if folder else "") + filename,
            "alias": str((head or base or {}).get("alias") or ""),
            "language": str(first.get("language") or ""),
            "versions": versions}


def chat_context(view) -> dict:
    """Plain map of the open chat for the top bar and the context view.

    ``view`` is a ChatView of the service, or None for the draft chat.
    """
    if view is None:
        return {
            "chatId": "", "isDraft": True, "isArchived": False, "title": "",
            "isNew": True, "goal": "",
            "titleEditable": False,
            "menuItems": [], "blocks": [], "prFiles": [], "newPending": [], "newNamed": [],
            "newGroups": [], "newCount": 0,
        }
    chat = dict(view)
    title = menu_rules.display_title(chat)
    shown = menu_rules.context_blocks(chat)
    blocks = [
        {"blockId": block["block_id"], "name": menu_rules.fragment_label(block),
         "version": block.get("version", 1),
         "group": attachment_rules.attachment_group(block.get("label"), block.get("source"))}
        for block in shown
    ]
    return {
        "chatId": chat["id"],
        "isDraft": False,
        "isArchived": menu_rules.is_archived(chat),
        "title": title.text,
        "isNew": title.key == "chat.new",
        "goal": chat.get("goal") or "",
        "titleEditable": menu_rules.title_editable(chat),
        "menuItems": menu_items_view(chat),
        "blocks": blocks,
        "prFiles": sent_pr_files(shown, blocks),
        "newPending": [
            {"name": name, "places": [place_view(p) for p in places]}
            for name, places in (chat.get("new_pending") or {}).items()
        ],
        "newGroups": new_groups_view(chat),
        "newCount": len(chat.get("new_pending") or {}),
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
    sectionChanged = Signal()
    # After archive, unarchive or delete: chat ids that may take the keyboard focus,
    # best first (the moved chat in its new place, then its old neighbours).
    focusChatRequested = Signal("QVariantList")
    # An action failed: (action name, {code, message, params}).
    actionFailed = Signal(str, "QVariant")
    # An action finished well: action name ("edit", "archive", "unarchive", "delete", "resolveNew").
    actionDone = Signal(str)
    # Saving a NEW_ name failed: (NEW_ name, error). Only that row shows it.
    newNameFailed = Signal(str, "QVariant")
    # Versions of a fragment: (block id, BlockView dict), or (block id, error of loading it).
    # Every loadBlock call ends in exactly one of the two.
    blockLoaded = Signal(str, "QVariant")
    # Both sides of a sent pull request file (loadPair): its key
    # "<base id>|<head id>" and pair_view's data, or an error.
    pairLoaded = Signal(str, "QVariant")
    pairFailed = Signal(str, "QVariant")
    blockFailed = Signal(str, "QVariant")
    # Title and goal of a chat loaded for the edit dialog.
    detailsLoaded = Signal("QVariant")
    # Tokens spent per model, from the usage log (usage_view).
    usageLoaded = Signal("QVariant")

    def __init__(self, ctx=None, parent=None):
        super().__init__(parent)
        # BridgeContext: service, tasks, app_state, events (None in shell tests).
        self.ctx = ctx
        self._model = ChatListModel(self)
        self._archived_model = ChatListModel(self)
        self._empty_key = ""
        self._view = None  # ChatView of the open chat (None: draft or not loaded)
        self._current = chat_context(None)
        self._requested_view = "list"
        self._menu_view = "list"
        self._archived_expanded = False  # remembered across restarts (startup.save_state)
        self._section = "chats"  # remembered across restarts (startup.save_state)
        self._ui_flags: dict = {}  # open/closed state of collapsible sections (remembered across restarts)
        self._focus_hint: list = []
        # Chats with a send running (pulsing dot) and chats whose send ended
        # while another chat was open (static dot until opened). Session only.
        self._working: set = set()
        self._unread: set = set()
        self._last_chats = None
        self._list_token = 0
        self._load_token = 0

        self._clock = QTimer(self)
        self._clock.setInterval(TIME_REFRESH_MS)
        self._clock.timeout.connect(self._tick)
        self._clock.start()

        if ctx is not None:
            ctx.events.chatsChanged.connect(self.refresh)
            ctx.events.chatChanged.connect(self._on_chat_changed)
            ctx.events.chatDeleted.connect(self._on_chat_deleted)
            ctx.events.sendStarted.connect(self._on_send_started)
            ctx.events.sendFinished.connect(self._on_send_finished)
            ctx.events.forkStarted.connect(self._on_fork_started)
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
    def chatCount(self) -> int:
        return self._model.rowCount()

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

    @Property(str, notify=sectionChanged)
    def section(self) -> str:
        """The side menu list: "chats", "archived", or "" (section entries)."""
        return self._section

    def _set_section(self, name: str) -> None:
        name = name if name in SECTIONS else ""
        if name != self._section:
            self._section = name
            self.sectionChanged.emit()

    # -- helpers ------------------------------------------------------------------
    @property
    def _open_id(self) -> str:
        return self.ctx.app_state.openChatId if self.ctx is not None else ""

    def _run(self, fn, on_ok=None, on_error=None) -> None:
        if self.ctx is None or self.ctx.service is None:
            return
        self.ctx.tasks.run(fn, on_ok, on_error)

    def _fail(self, action: str):
        def failed(error):
            self._focus_hint = []
            self.actionFailed.emit(action, error)
        return failed

    def _neighbours(self, chat_id: str) -> list:
        """Ids of the rows after and before a chat in the list that holds it."""
        for model in (self._model, self._archived_model):
            ids = [model.data(model.index(row, 0), int(Qt.ItemDataRole.UserRole) + 1)
                   for row in range(model.rowCount())]
            if chat_id in ids:
                at = ids.index(chat_id)
                return ids[at + 1:at + 2] + ids[max(0, at - 1):at][::-1]
        return []

    @Slot(str, bool, result=bool)
    def uiFlag(self, key: str, default: bool) -> bool:
        """Open state of a collapsible section, remembered across restarts."""
        return self._ui_flags.get(key, bool(default))

    @Slot(str, bool)
    def setUiFlag(self, key: str, value: bool) -> None:
        self._ui_flags[key] = bool(value)

    def ui_state(self) -> dict:
        """The remembered UI state: {"archivedExpanded": bool, "section": str,
        "flags": {key: bool}}."""
        return {"archivedExpanded": self._archived_expanded, "section": self._section,
                "flags": dict(self._ui_flags)}

    def restore_ui_state(self, archived_expanded: bool, flags: dict, section=None) -> None:
        self._set_archived_expanded(archived_expanded)
        self._ui_flags.update({str(k): bool(v) for k, v in flags.items()})
        if section is not None and (str(section) in SECTIONS or str(section) == ""):
            self._set_section(str(section))

    def _set_menu_view(self) -> None:
        chat = self._current if not self._current.get("isDraft") else {"draft": True}
        view = menu_rules.menu_view_for(chat or None, self._requested_view)
        if view != self._menu_view:
            self._menu_view = view
            self.menuViewChanged.emit()

    def _set_current(self, view) -> None:
        self._view = view
        self._current = chat_context(view)
        self.currentChanged.emit()
        self._set_menu_view()

    # -- list ---------------------------------------------------------------------
    @Slot()
    def refresh(self) -> None:
        """Reloads the chat list. list_chats also runs
        the hourly maintenance, so this stays off the GUI thread."""
        service = self.ctx.service if self.ctx is not None else None
        if service is None:
            return
        self._list_token += 1
        token = self._list_token

        def work():
            return service.list_chats()

        def done(result):
            if token != self._list_token:
                return
            self._apply_list(result)

        def failed(error):
            if token == self._list_token:
                self.actionFailed.emit("refresh", error)

        self._run(work, done, failed)

    def _apply_list(self, chats) -> None:
        self._last_chats = chats
        active, archived, empty = list_rows(chats)
        for row in active + archived:
            row["working"] = row["chatId"] in self._working
            row["unread"] = row["chatId"] in self._unread
        self._model.set_rows(active)
        self._archived_model.set_rows(archived)
        self._empty_key = empty
        self.listChanged.emit()
        self._sync_current(active + archived)
        if self._focus_hint:
            hint, self._focus_hint = self._focus_hint, []
            self.focusChatRequested.emit(hint)

    def _sync_current(self, rows) -> None:
        """Reloads the open chat when the list shows another title for it: the
        automatic title only emits chatsChanged, and a stale "New chat" context
        would open the rename field empty and defeat the unchanged-title check."""
        chat_id = self._open_id
        if not chat_id or self._current.get("chatId") != chat_id:
            return
        row = next((r for r in rows if r["chatId"] == chat_id), None)
        if row is not None and (row["title"], row["isNew"]) != (
                self._current.get("title"), self._current.get("isNew")):
            self._load_current()

    def _tick(self) -> None:
        self._model.refresh_times()

    # -- open chat ------------------------------------------------------------------
    def _on_open_chat_id(self) -> None:
        if self._open_id in self._unread:
            self._unread.discard(self._open_id)
            self._restamp()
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

        def failed(error):
            if token == self._load_token:
                self.actionFailed.emit("load", error)

        self._run(lambda: service.load_chat(chat_id), done, failed)

    @Slot()
    def loadUsage(self) -> None:
        """Reads the usage log on a worker; the answer comes as usageLoaded."""
        service = self.ctx.service if self.ctx is not None else None
        if service is None:
            return
        self._run(service.usage_summary, lambda summary: self.usageLoaded.emit(usage_view(summary)),
                  lambda error: self.actionFailed.emit("usage", error))

    def _on_fork_started(self, chat_id: str, _before: int) -> None:
        """A fork draft: the Context panel keeps showing the chat it comes
        from (files, names) until the first send, but as a draft, so no
        action reaches that chat."""
        service = self.ctx.service if self.ctx is not None else None
        if self._open_id or service is None:
            return
        self._load_token += 1
        token = self._load_token

        def done(view):
            if token == self._load_token and not self._open_id:
                context = chat_context(view)
                draft = chat_context(None)
                for key in ("blocks", "newGroups", "newCount", "newPending", "newNamed"):
                    draft[key] = context[key]
                self._view = None
                self._current = draft
                self.currentChanged.emit()

        self._run(lambda: service.load_chat(chat_id), done, lambda _error: None)

    def _on_chat_changed(self, chat_id: str) -> None:
        self.refresh()
        if chat_id and chat_id == self._open_id:
            self._load_current()

    def _on_chat_deleted(self, chat_id: str) -> None:
        self.refresh()
        if chat_id and chat_id == self._open_id:
            self._open_draft()

    def _restamp(self) -> None:
        """Re-applies the last list with the current working / unread dots."""
        if self._last_chats is not None:
            self._apply_list(self._last_chats)

    def _on_send_started(self, chat_id: str) -> None:
        if chat_id:
            self._working.add(chat_id)
            self._unread.discard(chat_id)
            self._restamp()

    def _on_send_finished(self, chat_id: str, result) -> None:
        finished = chat_id or str((result or {}).get("chat_id") or "")
        self._working.discard(chat_id)
        if finished and finished != self._open_id:
            self._unread.add(finished)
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

    @Slot(str)
    def openSection(self, name: str) -> None:
        """Shows the list of one section ("chats" or "archived")."""
        self._set_section(name)
        self.showList()

    @Slot()
    def showSections(self) -> None:
        """Back to the section entries."""
        self._set_section("")

    @Slot()
    def showContext(self) -> None:
        self._requested_view = "context"
        self._set_menu_view()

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
        self._edit_chat(chat_id, title, self._current.get("goal", ""), "rename")

    @Slot(str, str)
    def edit(self, title: str, goal: str) -> None:
        """Name and goal of the open chat."""
        self.editChat(self._open_id, title, goal)

    @Slot(str, str, str)
    def editChat(self, chat_id: str, title: str, goal: str) -> None:
        """Name and goal of any chat (EditChatDialog); it does not open it."""
        self._edit_chat(chat_id, title, goal, "edit")

    def _edit_chat(self, chat_id: str, title: str, goal: str, fail_action: str) -> None:
        """Saves title and goal; a failure is reported under fail_action ("edit" for the
        dialogs, "rename" for the inline rename in the top bar)."""
        if not chat_id or self.ctx is None or self.ctx.service is None:
            return
        service = self.ctx.service
        data = {"title": (title or "").strip(), "goal": goal or ""}
        self._run(lambda: service.edit_chat(chat_id, data),
                  self._after_edit("edit", chat_id), self._fail(fail_action))

    @Slot(str)
    def loadDetails(self, chat_id: str) -> None:
        """Loads the title and goal of a chat for the edit dialog; the result
        arrives in detailsLoaded as {chatId, title, isNew, goal}."""
        service = self.ctx.service if self.ctx is not None else None
        if not chat_id or service is None:
            return

        def done(view):
            context = chat_context(view)
            self.detailsLoaded.emit({
                "chatId": chat_id, "title": context["title"],
                "isNew": context["isNew"], "goal": context["goal"],
            })

        self._run(lambda: service.load_chat(chat_id), done, self._fail("edit"))

    @Slot(bool, result="QVariantList")
    def menuItemsFor(self, archived: bool) -> list:
        """Actions of the "..." menu of a chat that is (or is not) archived:
        [{id, labelKey, danger}]. The same rules as the open chat's menu."""
        return menu_items_view({"status": "archived" if archived else "active"})

    @Slot()
    def archive(self) -> None:
        self.archiveChat(self._open_id)

    @Slot()
    def unarchive(self) -> None:
        self.unarchiveChat(self._open_id)

    @Slot(str)
    def archiveChat(self, chat_id: str) -> None:
        self._set_archived(chat_id, True)

    @Slot(str)
    def unarchiveChat(self, chat_id: str) -> None:
        self._set_archived(chat_id, False)

    def _set_archived(self, chat_id: str, archive: bool) -> None:
        if not chat_id or self.ctx is None or self.ctx.service is None:
            return
        service = self.ctx.service
        action = "archive" if archive else "unarchive"
        self._focus_hint = [chat_id] + self._neighbours(chat_id)
        call = service.archive if archive else service.unarchive
        self._run(lambda: call(chat_id), self._after_edit(action, chat_id), self._fail(action))

    @Slot(result="QVariant")
    def deleteText(self) -> dict:
        """Msg {key, params} of the delete confirmation for the open chat."""
        return self.deleteTextFor((self._view or {}).get("title") or "")

    @Slot(str, result="QVariant")
    def deleteTextFor(self, title: str) -> dict:
        """Msg {key, params} of the delete confirmation for a chat title."""
        return menu_rules.delete_dialog_text({"title": title or ""}).as_dict()

    @Slot(str, result=str)
    def htmlEscape(self, text: str) -> str:
        """Chat title made safe for rich text (the delete dialog bolds it)."""
        return menu_rules.escape_html(text)

    @Slot()
    def deleteChat(self) -> None:
        """Deletes the open chat, then opens a new draft."""
        self.deleteChatById(self._open_id)

    @Slot(str)
    def deleteChatById(self, chat_id: str) -> None:
        """Deletes any chat. Only deleting the open chat opens a new draft."""
        if not chat_id or self.ctx is None or self.ctx.service is None:
            return
        service = self.ctx.service
        self._focus_hint = self._neighbours(chat_id)

        def done(_result):
            self.actionDone.emit("delete")
            if chat_id == self._open_id:
                self._open_draft()
            self.ctx.events.chatDeleted.emit(chat_id)
            self.ctx.events.chatsChanged.emit()

        self._run(lambda: service.delete_chat(chat_id), done, self._fail("delete"))

    # -- NEW_ names -----------------------------------------------------------------------
    @Slot(str, str)
    def resolveNew(self, name: str, real_name: str) -> None:
        """Gives a pending NEW_ name its real name."""
        self._resolve(name, {"name": name, "real_name": (real_name or "").strip()})

    @Slot(str)
    def ignoreNew(self, name: str) -> None:
        """Removes a pending NEW_ name from the list without naming it."""
        self._resolve(name, {"name": name})

    def _resolve(self, name: str, data: dict) -> None:
        chat_id = self._open_id
        if not chat_id or self.ctx is None or self.ctx.service is None:
            return
        service = self.ctx.service

        def failed(error):
            self._focus_hint = []
            self.actionFailed.emit("resolveNew", error)
            self.newNameFailed.emit(name, error)

        self._run(lambda: service.resolve_new(chat_id, data),
                  self._after_edit("resolveNew", chat_id), failed)

    # -- fragments ----------------------------------------------------------------------------
    @Slot(str, str, result="QVariantMap")
    def blockFor(self, real: str, labels: str) -> dict:
        """The sent block of the open chat that a file box of the last send
        stands for (real name and one of its labels, one per line; a box
        with both sides of a pull request file gives the After one):
        {blockId, name}, or {} when none is."""
        wanted = labels.split("\n") if labels else [""]
        found = {}
        for label in wanted:
            for block in menu_rules.context_blocks(dict(self._view) if self._view else {}):
                if (str(block.get("filename_real") or "") == real
                        and str(block.get("label") or "") == label):
                    found = {"blockId": block["block_id"], "name": menu_rules.fragment_label(block)}
        return found

    @Slot(str)
    def loadBlock(self, block_id: str) -> None:
        """Loads the versions of a fragment of the open chat (BlockVersionsDialog).

        Always answers with blockLoaded or blockFailed, both tagged with
        block_id: the dialog waits on one of them and must never hang."""
        chat_id = self._open_id
        if not chat_id or self.ctx is None or self.ctx.service is None:
            error = AppError(ErrorCode.CHAT_NOT_FOUND, "no open chat to read the fragment from")
            self.blockFailed.emit(block_id, error_dict(error))
            return
        service = self.ctx.service
        self._run(lambda: service.block(chat_id, block_id),
                  lambda view: self.blockLoaded.emit(block_id, view),
                  lambda error: self.blockFailed.emit(block_id, error))

    @Slot(str, str)
    def loadPair(self, base_id: str, head_id: str) -> None:
        """Loads both sides of a sent pull request file (either id may be
        "" for a file with one side) for the compare window. Always answers
        with pairLoaded or pairFailed, tagged "<base id>|<head id>"."""
        key = base_id + "|" + head_id
        chat_id = self._open_id
        if not chat_id or self.ctx is None or self.ctx.service is None:
            error = AppError(ErrorCode.CHAT_NOT_FOUND, "no open chat to read the fragment from")
            self.pairFailed.emit(key, error_dict(error))
            return
        service = self.ctx.service

        def work():
            return pair_view(service.block(chat_id, base_id) if base_id else None,
                             service.block(chat_id, head_id) if head_id else None)
        self._run(work, lambda view: self.pairLoaded.emit(key, view),
                  lambda error: self.pairFailed.emit(key, error))

    @Slot(str, str, result=str)
    def blockGroup(self, real: str, labels: str) -> str:
        """Files tab group of the sent block a last-send file box stands
        for ("snippet", "file", "folder" or "pr")."""
        wanted = labels.split("\n") if labels else [""]
        for block in menu_rules.context_blocks(dict(self._view) if self._view else {}):
            if (str(block.get("filename_real") or "") == real
                    and str(block.get("label") or "") in wanted):
                return attachment_rules.attachment_group(block.get("label"), block.get("source"))
        return attachment_rules.attachment_group(wanted[0], None)

    @Slot(str, str, result="QVariantMap")
    def pairFor(self, real: str, labels: str) -> dict:
        """The sent blocks of one pull request file of the open chat, from a
        file box of the last send (real name, labels one per line) or a
        Files tab row: {baseId, headId} ("" for a missing side), {} when
        it is not a pull request file."""
        wanted = labels.split("\n") if labels else []
        out = {"baseId": "", "headId": ""}
        for block in menu_rules.context_blocks(dict(self._view) if self._view else {}):
            label = str(block.get("label") or "")
            side = label.partition("/")[0]
            if (side in ("base", "head") and label in wanted
                    and str(block.get("filename_real") or "") == real):
                out[side + "Id"] = block["block_id"]
        return out if out["baseId"] or out["headId"] else {}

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
