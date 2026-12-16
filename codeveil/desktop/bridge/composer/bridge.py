"""ComposerBridge: state of the open chat's box, config, selectors
and the properties QML reads. The other parts (snippets, attachments,
pull request, send, edit) are mixins in this package."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Property, QObject, Slot

from .... import languages as _languages
from ....ui_logic import attachments as att
from ....ui_logic import autocomplete
from ....ui_logic import compose
from ....ui_logic import libraries as library_rules
from ....ui_logic import startup as startup_rules
from ....ui_logic import tokens as token_rules
from ....ui_logic.messages import Msg
from ...models.attachments import AttachmentsModel, SelectionModel
from ...models.code_lines import CodeLinesModel

from .attachments import AttachmentsMixin
from .edit import EditMixin
from .helpers import AUTOCOMPLETE_LANGUAGES, msg_dict
from .pull_request import PullRequestMixin
from .send import SendMixin
from .signals import ComposerSignals
from .snippets import SnippetsMixin


# Property notify signals.
stateChanged = ComposerSignals.stateChanged
textChanged = ComposerSignals.textChanged
tokenPartsChanged = ComposerSignals.tokenPartsChanged


class ComposerBridge(SnippetsMixin, AttachmentsMixin, PullRequestMixin, SendMixin,
                     EditMixin, QObject):
    """Message composer and sending. Exposed to QML as `composer`."""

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
                if language is not None and language.id in AUTOCOMPLETE_LANGUAGES:
                    code = fragment.get("full") if isinstance(fragment.get("full"), str) \
                        else fragment.get("code")
                    names.extend(autocomplete.names_in_code(str(code or "")))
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
        return key == "send.leaks" and self.canSend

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
