"""Message composer and sending.

Owns what is being written for the open chat: the message text, the
snippet chips (files, ranges, pasted code) with their language variant,
the images (never sent), the model and reasoning selectors, the tokens button,
the review (preview) and the send, plain or live.

Rules come from codeveil.ui_logic (attachments, compose, tokens,
startup); nothing is re-derived here. Every service call and every file
read runs on the task runner (worker threads); results come back on the
GUI thread. Only the base name and the code of each snippet are sent
(`fragments_payload`): paths never leave this module.

Texts for QML are Msg dicts: {"key", "params"} plus an optional
"verbatim" text appended after the translated key (provider errors are
shown verbatim, only their label is translated). A param may itself be
such a dict (translate the inner one first).
"""

from __future__ import annotations

import inspect
import mimetypes
import os
from typing import Optional

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication

from ... import languages as _languages
from ... import pr_review
from ... import review_gate
from ...chat.template import pr_review_request
from ...errors import ErrorCode
from ...ui_logic import attachments as att
from ...ui_logic import autocomplete
from ...ui_logic import compose
from ...ui_logic import failed_send
from ...ui_logic import libraries as library_rules
from ...ui_logic import pasted_code
from ...ui_logic.errors import error_display, is_retryable
from ...ui_logic import startup as startup_rules
from ...ui_logic import tokens as token_rules
from ...ui_logic.messages import Msg, msg
from ..models.attachments import AttachmentsModel, SelectionModel
from ..models.code_lines import CodeLinesModel

def msg_dict(message) -> Optional[dict]:
    """A Msg (or None) as a plain dict for QML."""
    return message.as_dict() if isinstance(message, Msg) else message


def run_long(tasks, fn, on_ok=None, on_error=None, on_event=None):
    """tasks.run for work that waits on the AI provider (sends): it goes
    to the runner's pool for long work when the runner has one
    (`long=True`), so short calls are never queued behind a send."""
    try:
        params = inspect.signature(tasks.run).parameters
    except (TypeError, ValueError):
        params = {}
    if "long" in params:
        return tasks.run(fn, on_ok, on_error, on_event, long=True)
    return tasks.run(fn, on_ok, on_error, on_event)


def local_path(value) -> str:
    """Local file path of a QUrl, a "file:" URL string or a plain path."""
    if isinstance(value, QUrl):
        return value.toLocalFile()
    text = str(value or "")
    if text.startswith("file:"):
        return QUrl(text).toLocalFile()
    return text


def scan_files(paths) -> list:
    """FileEntry list for files chosen one by one (no relative path)."""
    entries = []
    for path in paths:
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0
        entries.append(att.FileEntry(name=os.path.basename(path), size=size, path=path))
    return entries


def scan_folder(root) -> list:
    """FileEntry list for every file below a chosen folder, with a
    relative path "folder/sub/File.kt" that starts with the folder name
    (like the browser's webkitRelativePath). Files inside ignored folders
    are only counted (no stat); symbolic links to folders are not
    followed."""
    root = os.path.abspath(root)
    top = os.path.basename(root.rstrip("\\/")) or root
    entries = []
    for current, folders, files in os.walk(root):
        folders.sort()
        relative = os.path.relpath(current, root)
        parts = [top] + ([] if relative == "." else relative.replace("\\", "/").split("/"))
        ignored = any(part.lower() in att.IGNORED_FOLDERS for part in parts[1:])
        for name in sorted(files):
            path = os.path.join(current, name)
            size = 0
            if not ignored:
                try:
                    size = os.path.getsize(path)
                except OSError:
                    size = 0
            entries.append(att.FileEntry(
                name=name, relative_path="/".join(parts + [name]), size=size, path=path))
    return entries




def pr_fragments(items) -> list:
    """Composer snippets ({filename, label, code, ...}) of the base/head
    pieces of a pull request (service.pull_request). Each one is a whole
    attachment (the code is all of its text); the variant is detected."""
    fragments = []
    for item in items:
        name = str(item.get("filename") or "")
        code = str(item.get("code") or "")
        language = _languages.by_filename(name)
        variant = _languages.detect_variant(language.id, code) if language else ""
        fragments.append({"filename": name, "label": str(item.get("label") or ""),
                          "code": code, "mode": "auto", "full": code, "from": None,
                          "to": None, "variant": variant, "variant_auto": True, "source": "",
                          "patch": str(item.get("patch") or "")})
    return fragments

def _box_text(snapshot: dict) -> str:
    """What the box held when a send was taken: it goes back to the box if
    the send fails (never the pull request request added to the message)."""
    return snapshot.get("box_text", snapshot["message"])


class ComposerBridge(QObject):
    """Message composer and sending. Exposed to QML as `composer`."""

    # Derived state (selectors, buttons, tokens, error...) changed.
    stateChanged = Signal()
    # Pull request files were not sent: the files chip blinks.
    skippedAttention = Signal()
    textChanged = Signal()
    # A pull request file's preview (pairPreview): its index and
    # {"segments": [file boxes as review.focused_segments], "error"}.
    pairPreviewReady = Signal(int, "QVariant")
    # The bridge replaced the text (send cleared it, a failed send put it back).
    textReplaced = Signal(str)
    # The selection dialog data changed / is ready to be shown.
    selectionChanged = Signal()
    selectionReady = Signal()
    # The Context panel asks the composer to open an attachment (index).
    snippetRequested = Signal(int)
    # Code found in the message box ({segment, hint, code, languageId,
    # languageNameKey, name}): the box offers to turn it into a snippet.
    codeFound = Signal("QVariantMap")

    def __init__(self, ctx=None, parent=None):
        super().__init__(parent)
        # BridgeContext: service, tasks, app_state, events (None in shell tests).
        self.ctx = ctx
        self._attachments = AttachmentsModel(self)
        self._selection = SelectionModel(self)
        # Lines of a large text shown by the snippet dialog (read-only view).
        self._code_lines = CodeLinesModel(self)
        # Whether the snippet dialog shows the large-text view (its code is
        # not edited there: saving keeps the snippet's code).
        self._dialog_large = False
        self._config = None
        self._chat = compose.draft_chat({})
        self._draft_token = 0
        self._chat_key = self._key_of(self._chat)
        self._load_request = 0
        self._text = ""
        self._fragments = []
        # Files of the pull request in the box that were not sent, with why
        # (ui_logic.compose.pr_skipped_items); gone with its last piece.
        self._pr_skipped = []
        self._images = []
        # (pack ids imported, names declared, language ids) of the files to
        # send: the Libraries panel shows them before they are sent.
        self._pending_libraries = (set(), set(), set())
        # Where each library row sits in the panel ("main" or "other"),
        # fixed when the chat or the files to send change, not when a
        # switch is flipped: a row turned on stays where it was clicked.
        self._library_groups = {}
        self._draft_names = None
        self._model_value = ""
        self._error = None
        self._notice = None
        self._sending = set()
        self._reviewing = False
        self._reviewed = None
        self._last_send = None
        # (filename, label) of the attachment whose box the next preview
        # opens (reviewFile).
        self._review_focus = None
        # chat key -> what Retry / Edit need from the last failed send.
        self._failed = {}
        self._rows = []
        self._selection_meta = None
        self._evaluation = None
        self._scanning = False
        # True while a pull request link is read (pull_request); the box
        # and the send buttons are locked meanwhile.
        self._fetching_pr = False
        # Editing a sent message: {"key", "turn", "number", "text", "fragments"}
        # (the chat key, the message turn and ordinal, and the box before the
        # edit, for Cancel); None when not editing.
        self._token_parts = None
        self._editing = None
        # Fork: {"chat_id", "before", "title"} of the draft being forked, or None.
        self._fork = None
        if ctx is not None:
            app_state = ctx.app_state
            events = ctx.events
            app_state.openChatIdChanged.connect(self._on_open_chat_changed)
            events.chatOpened.connect(self._on_chat_opened)
            events.chatChanged.connect(self._on_chat_changed)
            events.settingsChanged.connect(self._reload_config)
            events.reviewRequested.connect(self.review)
            if ctx.service is not None:
                self._reload_config()
                self._open(app_state.openChatId, fresh=True)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @property
    def _service(self):
        return self.ctx.service if self.ctx is not None else None

    def _key_of(self, chat) -> str:
        if chat.get("draft"):
            return "draft:%d" % self._draft_token
        return "chat:" + str(chat.get("id"))

    def _chat_id(self, chat=None) -> str:
        """Id for the service and the events: "" for the draft."""
        chat = chat if chat is not None else self._chat
        return "" if chat.get("draft") else str(chat.get("id") or "")

    def _chosen(self) -> Optional[dict]:
        if not self._model_value:
            return None
        return compose.split_model_value(self._model_value)

    def _diagnosis(self):
        return startup_rules.startup_diagnosis(self._config, self._chosen())

    def _blocked(self) -> bool:
        return startup_rules.startup_blocked(self._chat, self._diagnosis())

    def _archived(self) -> bool:
        return self._chat.get("status") == "archived"

    def _busy(self) -> bool:
        return self._chat_key in self._sending

    def _has_models(self) -> bool:
        return bool((self._config or {}).get("providers"))

    def _languages(self) -> list:
        """Language entries for the UI (ui_logic.attachments.language_entries)."""
        return att.language_entries((self._config or {}).get("languages"))

    def _extensions(self) -> list:
        """Every supported extension, the ones used in the open chat first."""
        return att.supported_extensions(self._languages(), self._chat.get("blocks"),
                                        self._fragments)

    def _set_error(self, value) -> None:
        self._error = value
        self.stateChanged.emit()

    def _set_error_msg(self, message: Optional[Msg]) -> None:
        self._set_error(msg_dict(message))

    def _refresh_chips(self) -> None:
        if self._pr_skipped and not any(
                att.attachment_group(f.get("label"), f.get("source")) == "pr"
                for f in self._fragments):
            self._pr_skipped = []
        self._attachments.reset_items(self._fragments, self._images, self._languages())
        self._pending_libraries = library_rules.pending_info(self._fragments)
        self._rebuild_library_groups()
        self._draft_names = None
        if self._fragments or self._images:
            self._drop_nothing_error()
        self.stateChanged.emit()

    def _names(self) -> list:
        """Names to suggest: the attached snippets (newest first, file
        names and their declarations) and then the chat map."""
        if self._draft_names is None:
            names = []
            for fragment in reversed(self._fragments):
                filename = str(fragment.get("filename") or "")
                stem = filename.rsplit(".", 1)[0]
                if stem:
                    names.append(stem)
                language = _languages.by_filename(filename)
                if language is not None and language.suggests_names:
                    code = fragment.get("full") if isinstance(fragment.get("full"), str) \
                        else fragment.get("code")
                    names.extend(autocomplete.names_in_code(str(code or ""), language))
            self._draft_names = list(dict.fromkeys(names))
        return self._draft_names + list(self._chat.get("names") or [])

    @Slot(str, int, result="QVariantMap")
    def suggestNames(self, text: str, caret: int) -> dict:
        """Names that complete the words before the caret
        (ui_logic.autocomplete.suggest): {"start", "items"}."""
        if not self.inputEnabled:
            return {"start": -1, "items": []}
        return autocomplete.suggest(text, caret, self._names())

    def _replace_text(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self.textChanged.emit()
        self.textReplaced.emit(text)

    # ------------------------------------------------------------------
    # Config and the open chat
    # ------------------------------------------------------------------

    @Slot()
    def _reload_config(self) -> None:
        service = self._service
        if service is None:
            return
        # Settings (terms, lists, models) change what a send finds: a
        # review made before is no longer what would go out.
        self._reviewed = None
        self.ctx.tasks.run(service.config_json, self._config_loaded, self._set_error_from)

    def _config_loaded(self, config) -> None:
        first = self._config is None
        self._config = config or {}
        options = [o["value"] for o in compose.model_options(self._config)]
        if self._model_value not in options:
            self._model_value = compose.default_model_value(self._config) or (options[0] if options else "")
        if first and self._chat.get("draft"):
            # The draft built before the config arrived gets its defaults.
            self._new_draft()
        self._refresh_chips()

    def _new_draft(self) -> None:
        self._draft_token += 1
        self._chat = compose.draft_chat(self._config)
        self._chat_key = self._key_of(self._chat)
        self._rebuild_library_groups()

    def _open(self, chat_id: str, fresh: bool = False) -> None:
        """Shows the chat `chat_id` ("" = a new draft). Opening or
        reloading a chat drops the last review: it must be made again."""
        self._load_request += 1
        self._reviewed = None
        if fresh:
            # Another chat: an error of the one left behind does not apply.
            self._error = None
        if not chat_id:
            if fresh or not self._chat.get("draft"):
                self._new_draft()
            self.stateChanged.emit()
            return
        request = self._load_request
        service = self._service
        if service is None:
            return

        def loaded(view):
            if request != self._load_request:
                return
            self._show_chat(view)

        def failed(error):
            if request == self._load_request:
                self._set_error_from(error)

        self.ctx.tasks.run(lambda: service.load_chat(chat_id), loaded, failed)

    def _show_chat(self, view) -> None:
        self._chat = dict(view)
        self._chat_key = self._key_of(self._chat)
        self._refresh_chips()

    @Slot()
    def _on_open_chat_changed(self) -> None:
        self._open(self.ctx.app_state.openChatId, fresh=True)

    @Slot(str)
    def _on_chat_opened(self, chat_id: str) -> None:
        # "New chat" while a draft is already open still starts a new one.
        if chat_id == self.ctx.app_state.openChatId:
            if not chat_id:
                self._empty_box()
            self._open(chat_id, fresh=True)

    def _empty_box(self) -> None:
        """A new chat starts with an empty box: no text, snippets, images or
        pull request notice of the chat left behind. (A fork fills its box
        right after it opens its draft.)"""
        self._fragments = []
        self._images = []
        self._pr_skipped = []
        self._notice = None
        self._review_focus = None
        self._replace_text("")
        self._refresh_chips()

    @Slot(str)
    def _on_chat_changed(self, chat_id: str) -> None:
        if chat_id and chat_id == self.ctx.app_state.openChatId:
            self._open(chat_id)

    # ------------------------------------------------------------------
    # Properties for QML
    # ------------------------------------------------------------------

    @Property(QObject, constant=True)
    def attachments(self):
        return self._attachments

    @Property(QObject, constant=True)
    def selection(self):
        return self._selection

    def _get_text(self) -> str:
        return self._text

    def _set_text(self, value: str) -> None:
        value = str(value or "")
        if value != self._text:
            self._text = value
            self.textChanged.emit()
            self._drop_nothing_error()
            self._drop_pr_without_link()

    def _drop_pr_without_link(self) -> None:
        """The pieces of a pull request go with its link: once the user
        deletes the link from the box, they leave too (pasting it again
        reads them again). Pieces with no link known (an older draft) stay."""
        text = self._text or ""
        kept = [f for f in self._fragments
                if not f.get("pr_link") or str(f["pr_link"]) in text]
        if len(kept) == len(self._fragments):
            return
        self._fragments = kept
        self._pr_skipped = []
        self._refresh_chips()
        self.stateChanged.emit()

    def _drop_nothing_error(self) -> None:
        """"Write a message or add a snippet" goes away once there is something."""
        if isinstance(self._error, dict) and self._error.get("key") == "send.nothing":
            self._set_error(None)

    text = Property(str, _get_text, _set_text, notify=textChanged)

    @Property(int, notify=stateChanged)
    def editingTurn(self) -> int:
        """Turn of the sent message being edited in the box (0: none)."""
        return self._editing["turn"] if self._editing_here() else 0

    @Property(int, notify=stateChanged)
    def editingNumber(self) -> int:
        """Ordinal (1, 2, ...) of the message being edited (0: none)."""
        return self._editing["number"] if self._editing_here() else 0

    @Property(str, notify=stateChanged)
    def forkTitle(self) -> str:
        """Title of the chat the open draft forks from ("" when not a fork)."""
        return str(self._fork.get("title") or "") if self._forking_here() else ""

    @Property(bool, notify=stateChanged)
    def ready(self) -> bool:
        return self._config is not None

    @Property(bool, notify=stateChanged)
    def isDraft(self) -> bool:
        return bool(self._chat.get("draft"))

    @Property(bool, notify=stateChanged)
    def archived(self) -> bool:
        return self._archived()

    @Property(bool, notify=stateChanged)
    def blocked(self) -> bool:
        return self._blocked()

    @Property(bool, notify=stateChanged)
    def busy(self) -> bool:
        return self._busy()

    @Property(bool, notify=stateChanged)
    def reviewing(self) -> bool:
        return self._reviewing

    @Property(bool, notify=stateChanged)
    def inputEnabled(self) -> bool:
        """The message field and the attach menu."""
        return (self.ready and not self._archived() and not self._blocked()
                and not self._fetching_pr)

    @Property(bool, notify=stateChanged)
    def canSend(self) -> bool:
        """Review and Send buttons (send_buttons_enabled)."""
        return (self.ready and not self._reviewing and not self._fetching_pr
                and startup_rules.send_buttons_enabled(self._chat, self._busy(),
                                                       self._blocked()))

    @Property(bool, notify=stateChanged)
    def fetchingPr(self) -> bool:
        """A pull request link is being read: QML shows a loading line."""
        return self._fetching_pr

    @Property(str, notify=stateChanged)
    def placeholderKey(self) -> str:
        return startup_rules.compose_placeholder_key(self._blocked(), self._chat)

    @Property("QStringList", notify=stateChanged)
    def extensions(self) -> list:
        return self._extensions()

    @Property("QVariantList", notify=stateChanged)
    def modelOptions(self) -> list:
        """[{value, label}]; empty without providers (QML shows model.none)."""
        return compose.model_options(self._config)

    @Property(str, notify=stateChanged)
    def chosenProvider(self) -> str:
        """Provider of the model selector ("" without models); the startup
        bridge is told about it (startup.setChosenProvider) from QML."""
        chosen = self._chosen()
        return (chosen or {}).get("provider") or ""

    @Property(int, notify=stateChanged)
    def modelIndex(self) -> int:
        values = [o["value"] for o in compose.model_options(self._config)]
        return values.index(self._model_value) if self._model_value in values else -1

    @Property("QVariantList", notify=stateChanged)
    def reasoningOptions(self) -> list:
        """Msg dicts of the picker options ("Default (high)", Low, ...)."""
        level = compose.model_default_level(self._config, self._chosen())
        return [msg_dict(compose.reasoning_option_text(value, level))
                for value in compose.REASONING_LEVELS]

    @Property(int, notify=stateChanged)
    def reasoningIndex(self) -> int:
        return compose.REASONING_LEVELS.index(compose.chat_reasoning_value(self._chat))

    @Property(bool, notify=stateChanged)
    def reasoningEnabled(self) -> bool:
        # Not during a send: the chat is locked until it ends.
        return self._has_models() and not self._archived() and not self._busy()

    def _library_rows(self) -> list:
        pending, declared, langs = self._pending_libraries
        return library_rules.panel_rows(self._chat, pending, declared, langs)

    def _rebuild_library_groups(self) -> None:
        self._library_groups = library_rules.groups(self._library_rows())

    @Property("QVariantList", notify=stateChanged)
    def libraries(self) -> list:
        """Rows of the Libraries panel (ui_logic.libraries.panel_rows), each
        with its "group" in the panel (ui_logic.libraries.place)."""
        return library_rules.place(self._library_rows(), self._library_groups)

    @Property(bool, notify=stateChanged)
    def librariesEnabled(self) -> bool:
        # Like the reasoning picker: not in an archived chat nor during a send.
        return not self._archived() and not self._busy()

    @Slot(str, bool)
    def setLibrary(self, pack_id: str, enabled: bool) -> None:
        """Turns a library pack on or off for the open chat. The draft keeps
        the choice in memory and sends it with its first message; a created
        chat saves it right away and gets the previous lists back if saving
        fails. It counts from the next send on."""
        if not self.librariesEnabled:
            return
        chat = self._chat
        previous = (list(chat.get("packs_on") or []), list(chat.get("packs_off") or []))
        packs_on, packs_off = library_rules.choose(chat, str(pack_id), bool(enabled))
        if (packs_on, packs_off) == previous:
            return
        chat["packs_on"], chat["packs_off"] = packs_on, packs_off
        self.stateChanged.emit()
        if chat.get("draft") or self._service is None:
            return
        chat_id = chat["id"]
        service = self._service

        def saved(result):
            if self._chat.get("id") == chat_id:
                self._chat["packs_on"] = list(result.get("packs_on") or [])
                self._chat["packs_off"] = list(result.get("packs_off") or [])
                self.stateChanged.emit()

        def failed(error):
            if self._chat.get("id") == chat_id:
                self._chat["packs_on"], self._chat["packs_off"] = previous
            self._set_error_from(error)

        self.ctx.tasks.run(
            lambda: service.set_libraries(chat_id, {"packs_on": packs_on, "packs_off": packs_off}),
            saved, failed)

    @Property("QVariantMap", notify=stateChanged)
    def tokens(self) -> dict:
        state = token_rules.tokens_button(self._chat)
        return {"enabled": state["enabled"], "summary": state["summary"],
                "input": state["input"], "output": state["output"],
                "title": msg_dict(state["title"]),
                "partialSuffix": msg_dict(state["partial_suffix"])}

    @Property("QVariantMap", notify=stateChanged)
    def tokensPopover(self) -> dict:
        data = token_rules.tokens_popover(self._chat)
        if data is None:
            return {}
        return {"input": data["input"], "output": data["output"], "total": data["total"],
                "inputShare": data["input_share"], "outputShare": data["output_share"],
                "partial": data["partial"], "partialNote": msg_dict(data["partial_note"]),
                "spent": data["spent"]}

    tokenPartsChanged = Signal()

    @Property("QVariant", notify=tokenPartsChanged)
    def tokenParts(self):
        """Estimated split of the last request (loadTokenParts), or None."""
        return self._token_parts

    @Slot()
    def loadTokenParts(self) -> None:
        """Rebuilds the split of the open chat's last request on a worker
        (when the tokens popover opens); the answer comes as tokenParts."""
        chat_id = self._chat_id(self._chat)
        service = self._service
        if not chat_id or service is None or self.ctx is None:
            self._set_token_parts(None)
            return
        language = self._ui_language()

        def work():
            return token_rules.estimated_parts(service.prompt_parts(chat_id, language))

        def done(parts):
            if self._chat_id(self._chat) == chat_id:
                self._set_token_parts(parts)

        self.ctx.tasks.run(work, done, lambda _error: self._set_token_parts(None))

    def _set_token_parts(self, parts) -> None:
        self._token_parts = parts
        self.tokenPartsChanged.emit()

    @Property("QVariant", notify=stateChanged)
    def error(self):
        return self._error

    @Property(bool, notify=stateChanged)
    def errorOffersReview(self) -> bool:
        """The error is a send blocked for leaks and a review can run now:
        QML shows a Review button next to it. The review opens the leak
        report in the right panel, where the user can send anyway."""
        key = (self._error or {}).get("key") if isinstance(self._error, dict) else None
        # It stays while the report that opens by itself is being made.
        return key == "send.leaks" and (self.canSend or self._reviewing)

    @Property("QVariant", notify=stateChanged)
    def notice(self):
        return self._notice

    @Property("QVariantList", notify=stateChanged)
    def prSkipped(self):
        """Pull request files not sent: [{path, name, reason, why}]."""
        return self._pr_skipped

    @Property(bool, notify=stateChanged)
    def scanning(self) -> bool:
        return self._scanning

    # ------------------------------------------------------------------
    # Selectors
    # ------------------------------------------------------------------

    @Slot(int)
    def setModel(self, index: int) -> None:
        options = compose.model_options(self._config)
        if 0 <= index < len(options):
            self._model_value = options[index]["value"]
            self.stateChanged.emit()

    @Slot(int)
    def setReasoning(self, index: int) -> None:
        """Kept on the chat: the draft keeps it in memory and sends it
        with its first message; a created chat saves it right away and
        gets the previous level back if saving fails."""
        if (not 0 <= index < len(compose.REASONING_LEVELS) or self._archived()
                or self._busy()):
            return
        value = compose.REASONING_LEVELS[index]
        level = None if value == "default" else value
        chat = self._chat
        previous = chat.get("reasoning_effort") or None
        if level == previous:
            return
        chat["reasoning_effort"] = level
        self.stateChanged.emit()
        if chat.get("draft") or self._service is None:
            return
        chat_id = chat["id"]
        service = self._service

        def saved(result):
            if self._chat.get("id") == chat_id:
                self._chat["reasoning_effort"] = result.get("reasoning_effort") or None
                self.stateChanged.emit()

        def failed(error):
            if self._chat.get("id") == chat_id:
                self._chat["reasoning_effort"] = previous
            self._set_error_from(error)

        self.ctx.tasks.run(
            lambda: service.set_reasoning(chat_id, {"reasoning_effort": level}), saved, failed)

    # ------------------------------------------------------------------
    # Snippets (SnippetDialog)
    # ------------------------------------------------------------------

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

    # -- code pasted in the message box (ui_logic.pasted_code) ----------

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

    # ------------------------------------------------------------------
    # Files and folders (AttachmentsDialog)
    # ------------------------------------------------------------------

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

    # ------------------------------------------------------------------
    # Images (never sent)
    # ------------------------------------------------------------------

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

    # ------------------------------------------------------------------
    # Review and send
    # ------------------------------------------------------------------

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

    def _pr_message(self):
        """(message to send, note, link) while the box holds pull request
        pieces (link: the first pull request link of the box, "" if none):
        the note is the user's own words without any pull request link (the
        link never travels) and the message adds the review request after
        them. None without pull request pieces. The box keeps what the user
        wrote, link included: the request only goes in what is sent (and in
        its own box of the preview)."""
        if not any(att.attachment_group(f.get("label"), f.get("source")) == "pr"
                   for f in self._fragments):
            return None
        note = self._text or ""
        found = pr_review.find_link(note)
        link = found[0] if found else ""
        while found is not None:
            note = found[1]
            found = pr_review.find_link(note)
        note = note.strip()
        request = pr_review_request(self._ui_language() or None)
        return (note + "\n\n" + request if note else request), note, link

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
            "draft": self._draft_data(chat),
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

    def _draft_data(self, chat) -> dict:
        """compose.draft_data plus the project the draft is saved in."""
        data = compose.draft_data(chat)
        if chat and chat.get("draft") and self.ctx is not None and self.ctx.app_state is not None:
            place = getattr(self.ctx.app_state, "draftPlace", None) or {}
            if place.get("projectId"):
                data["project_id"] = place["projectId"]
                data["subproject_id"] = place.get("subprojectId") or None
        return data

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

    def _pr_link(self):
        """(link, the rest of the message) when the message holds a GitHub
        pull request or compare link to read: nothing else is attached, or
        only the pieces of another pull request (the user pasted a new link
        over the old one: its pieces are replaced). None otherwise
        (pr_review.find_link)."""
        if self._images:
            return None
        found = pr_review.find_link(self._text or "")
        if found is None or not self._fragments:
            return found
        loaded = {str(f.get("pr_link") or "") for f in self._fragments}
        if not all(att.attachment_group(f.get("label"), f.get("source")) == "pr"
                   for f in self._fragments) or "" in loaded:
            return None
        return found if found[0] not in loaded else None

    def _fetch_pr(self, found, then) -> None:
        """Reads the pull request with gh on a worker, then replaces the
        link with the review message and the base/head snippets and runs
        `then` (the send or the review the user asked for). The link itself
        is never sent."""
        service = self._service
        if service is None or self._fetching_pr or self.ctx is None:
            return
        self._error = None
        self._notice = None
        self._pr_skipped = []
        self._fetching_pr = True
        self.stateChanged.emit()
        key = self._chat_key
        request = self._load_request
        language = self._ui_language()
        link = found[0]
        typed = self._text

        def done(result):
            self._fetching_pr = False
            if key != self._chat_key or request != self._load_request or self._text != typed:
                self.stateChanged.emit()
                return
            # The box keeps the user's text and the link: the review request
            # is added to what is sent only (_pr_message). The pieces of a
            # pull request read before (another link) give way to these.
            self._fragments = [f for f in self._fragments
                               if att.attachment_group(f.get("label"), f.get("source")) != "pr"]
            self._fragments.extend(dict(f, pr_link=link)
                                   for f in pr_fragments(result.get("fragments") or []))
            self._refresh_chips()
            skipped = result.get("skipped") or []
            self._pr_skipped = [dict(item, why=msg_dict(item["why"]))
                                for item in compose.pr_skipped_items(skipped)]
            if self._pr_skipped and then == self.send:
                # Some files will not go: never send on the user's behalf
                # then. The Context panel shows which and why; the next Send
                # sends the box as it is (the link is gone, nothing is read
                # again).
                self.stateChanged.emit()
                if self.ctx.app_state is not None:
                    self.ctx.app_state.showContext("files")
                self.skippedAttention.emit()
                return
            then()
            if self._pr_skipped:
                self.skippedAttention.emit()
            self.stateChanged.emit()

        def failed(error):
            self._fetching_pr = False
            self._set_error_from(error)

        self.ctx.tasks.run(lambda: service.pull_request(link, language), done, failed)

    def _pair_indexes(self, index: int) -> list:
        """Indexes of the snippets shown by the Files tab row of `index`:
        both sides of a pull request file (ui_logic.attachments.pr_pairs),
        else just that one."""
        if not 0 <= index < len(self._fragments):
            return []
        pairs = att.pr_pairs(self._fragments)
        key = pairs[index]["pair"]
        if not key:
            return [index]
        return [i for i, pair in enumerate(pairs) if pair["pair"] == key]

    @Slot(str, str, result=int)
    def fileIndex(self, real: str, labels: str) -> int:
        """Index of the pending snippet that a file box of the preview
        stands for (its real name and one of its labels, one per line), so
        the Review tab can open that file's window; -1 when none is."""
        wanted = labels.split("\n") if labels else [""]
        for i, fragment in enumerate(self._fragments):
            if (str(fragment.get("filename") or "") == real
                    and str(fragment.get("label") or "") in wanted):
                return i
        return -1

    @Slot(str, str, result=str)
    def fileGroup(self, real: str, labels: str) -> str:
        """Files tab group of the pending snippet a preview file box
        stands for ("snippet", "file", "folder" or "pr")."""
        index = self.fileIndex(real, labels)
        if index < 0:
            first = (labels.split("\n") or [""])[0]
            return att.attachment_group(first, None)
        fragment = self._fragments[index]
        return att.attachment_group(fragment.get("label"), fragment.get("source"))

    @Slot(int, result="QVariantMap")
    def pairData(self, index: int) -> dict:
        """Both sides of the pull request file of attachment `index`, for
        the compare dialog: {name, base: {code, filename} or None, head:
        ..., patch} with the real code (the //@ai markers say which lines
        each piece is) and the patch GitHub gave ("" for older drafts).
        Any other snippet (typed, a file, a folder piece) comes as its only
        side, head, with plain=True: the dialog then shows its code and how
        it will be sent."""
        out = {"name": "", "base": None, "head": None, "patch": "", "plain": False}
        for i in self._pair_indexes(index):
            fragment = self._fragments[i]
            side, _, folder = str(fragment.get("label") or "").partition("/")
            if side not in ("base", "head"):
                out["name"] = att.display_name(fragment.get("filename"), fragment.get("label"))
                out["head"] = {"code": str(fragment.get("code") or ""),
                               "filename": str(fragment.get("filename") or "")}
                out["plain"] = True
                continue
            out["name"] = (folder + "/" if folder else "") + str(fragment.get("filename") or "")
            out[side] = {"code": str(fragment.get("code") or ""),
                         "filename": str(fragment.get("filename") or "")}
            out["patch"] = out["patch"] or str(fragment.get("patch") or "")
        return out

    @staticmethod
    def _pair_codes(data) -> tuple:
        """(base code, head code, patch) of a pairData dict."""
        data = data if isinstance(data, dict) else {}

        def code(side):
            return str(side.get("code") or "") if isinstance(side, dict) else ""
        return code(data.get("base")), code(data.get("head")), str(data.get("patch") or "")

    @Slot("QVariant", result="QVariantList")
    def pairLines(self, data) -> list:
        """Unified view of a pull request file (pairData): the GitHub patch
        as GitHub shows it, [{kind, text, old, new}]; without a patch (an
        older draft) a diff of the two sent sides."""
        base, head, patch = self._pair_codes(data)
        if patch:
            return att.patch_lines(patch)
        return att.pair_diff(base, head)

    @Slot("QVariant", result="QVariantList")
    def pairSplit(self, data) -> list:
        """Side by side view of a pull request file (pairData): rows
        [{left, right}] from the GitHub patch, or from the two sent sides."""
        base, head, patch = self._pair_codes(data)
        return att.patch_split(patch) if patch else att.pair_split(base, head)

    @Slot(str, str, result="QVariantList")
    def textLines(self, base: str, head: str) -> list:
        """Unified view of two texts (both sides of a sent pull request
        file, real code): [{kind, text, old, new}] as in pairLines, with
        the file's own line numbers (from the //@ai markers)."""
        return att.pair_diff(base, head)

    @Slot(str, result="QVariantList")
    def lineNumbers(self, text: str) -> list:
        """The file's own number of each line of a text as shown (0 on a
        //@ai marker line): the gutter of Before / After."""
        return att.line_numbers(text)

    @Slot(str, str, result=str)
    def fixBefore(self, head: str, fix: str) -> str:
        """The sent After lines a fix the AI suggests replaces (its
        "//@ai head, lines A-B" comment), for the fix's compare window."""
        return att.fix_before(head, fix)

    @Slot(str, str, result="QVariantList")
    def textSplit(self, base: str, head: str) -> list:
        """Side by side view of two texts (the sides of a changed file as
        they travel, obfuscated): rows [{left, right}] as in pairSplit."""
        return att.pair_split(base, head)

    @Slot(int)
    def removePair(self, index: int) -> None:
        """Removes every snippet of the Files tab row of `index` (both sides
        of a pull request file)."""
        indexes = self._pair_indexes(index)
        if not indexes:
            return
        self._fragments = [f for i, f in enumerate(self._fragments) if i not in indexes]
        self._refresh_chips()

    @Slot(int)
    def pairPreview(self, index: int) -> None:
        """How attachment `index` will travel (both sides of a pull request
        file, or one snippet):
        the preview of the next send, quietly (the panel stays as it is),
        reduced to that file's boxes; the answer is pairPreviewReady."""
        indexes = self._pair_indexes(index)
        if not indexes or self.ctx is None or self._service is None:
            self.pairPreviewReady.emit(index, {"segments": [], "error": None})
            return
        from .review import focused_segments
        focus = [[str(self._fragments[i].get("filename") or ""),
                  str(self._fragments[i].get("label") or "")] for i in indexes]
        snapshot = self._snapshot()
        body = self._body(snapshot)
        service = self._service
        chat_id = snapshot["chat_id"]
        if chat_id:
            work = lambda: service.preview(chat_id, body)  # noqa: E731
        else:
            work = lambda: service.draft_preview(body)  # noqa: E731
        key = snapshot["key"]

        def done(result):
            if key != self._chat_key:
                return
            result = dict(result or {})
            self.pairPreviewReady.emit(index, {
                "segments": focused_segments(result, focus),
                "error": error_display(result["error"]) if result.get("error") else None})

        def failed(error):
            if key == self._chat_key:
                self.pairPreviewReady.emit(index, {"segments": [], "error": error_display(error)})

        self.ctx.tasks.run(work, done, failed)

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
        self._start_review()

    def _start_review(self, keep_error: bool = False) -> None:
        """review(); keep_error leaves the error under the box (the review
        that opens by itself after a send blocked for leaks)."""
        if self._reviewing or not self.canSend:
            return
        self._notice = None
        found = self._pr_link()
        if found is not None:
            self._fetch_pr(found, self.review)
            return
        if not keep_error:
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
            if snapshot["key"] == self._chat_key and not keep_error:
                self._set_error_from(error)
            else:
                # The automatic report after a blocked send keeps the leak
                # error and its Review button.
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

    # -- review before sending (review_gate.py) ---------------------------------
    reviewGateChanged = Signal()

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

    # ------------------------------------------------------------------
    # Edit a sent message / fork from it
    # ------------------------------------------------------------------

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
            if report:
                # The leak report opens by itself: its list says the file
                # and lines of each leak, and the file rows open (the files
                # are back in the box). Once the send has fully ended.
                key = snapshot["key"]
                QTimer.singleShot(0, lambda: self._review_after_leaks(key))
        else:
            self._send_failed(snapshot, error or msg_dict(msg("send.notSent")))
        return retryable

    def _review_after_leaks(self, key) -> None:
        if key == self._chat_key and (self._error or {}).get("key") == "send.leaks":
            self._start_review(keep_error=True)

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
