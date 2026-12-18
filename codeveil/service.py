"""Transport-agnostic application API.

Every operation the UI uses lives here, so that every front end (the
desktop app, the tests) gets the same behavior:
configuration, settings and API keys, chats, the draft chat, chat
actions, titles and block versions. Methods take plain Python values
and dicts and return plain dicts and lists (the shapes of
contract.py). Errors raise AppError subclasses with a stable code and a
status class (see errors.AppError).

Per-chat locking and the read-only check of archived chats are done
here. The service keeps no per-call state, so it can be called from
several threads at once.

Live sends report through an `on_event(kind, data)` callback instead
of writing a stream: the progress events of the provider ("reasoning",
"text", ...), then exactly one "done" ({"result": <send view>}) or, if
something fails after the first event, one "error" ({"error": <error
object>}). A failure before the first event raises as usual.

There is no transport here: the UI calls these methods in process.
"""

from __future__ import annotations

import contextlib
import threading
import time
from pathlib import Path
from typing import List, Optional

from . import languages, migrations
from .configuration import settings, settings_key
from .chat.api import last_sent_message, preview_turn_api, prompt_parts, send_turn_api
from .chat import packs
from .chat.auto_title import AutoTitle
from .chat.projects import ProjectError, ProjectStore
from .chat.rewind import fork_copy, message_source, rewind
from .usage import UsageLog
from .chat.template import (
    custom_system_text, default_system_text, missing_placeholders,
)
from .i18n import available_languages
from .chat.chats import (
    NEW_CHAT_TITLE,
    ChatError,
    ChatStore,
    archived_error,
    chat_reasoning,
    check_paths,
    validate_id,
)
from .configuration.config import auto_title_enabled, default_home, load_config, maintenance_days
from .contract import (
    ArchiveResult,
    BlockView,
    ChatListItem,
    ChatLock,
    ChatPlace,
    ChatTitle,
    ChatView,
    ConfigView,
    ConnectionResult,
    ConnectionTestRequest,
    CreateChatRequest,
    DraftTurnRequest,
    EditChatRequest,
    EventCallback,
    KeyResult,
    LastSent,
    LibrariesRequest,
    LibrariesResult,
    PromptParts,
    MessageSource,
    UsageSummary,
    LiveEvent,
    MaintenanceResult,
    MoveChatRequest,
    NameRequest,
    OkResult,
    ProjectView,
    SubprojectView,
    PreviewResult,
    PullRequestView,
    ReasoningRequest,
    ReasoningResult,
    ResolveNewRequest,
    ResolveNewResult,
    SaveKeyRequest,
    SaveSettingsResult,
    SegmentView,
    SendResult,
    SettingsRequest,
    SettingsView,
    SystemInstructionsSaved,
    SystemInstructionsView,
    TurnRequest,
)
from .errors import AppError, ErrorCode, error_payload
from .core.naming import name_new
from .configuration.settings import SettingsError
from .core.textproc import Options
from .chat.turns import Fragment
from .chat.response import (
    BLOCK_LANGUAGES_KEY, BlockContext, restore_block, split_segments, valid_choice,
)
from .chat.views import (
    api_preview_view,
    api_result_view,
    block_view,
    chat_view,
    config_view,
)

# Seconds between two chat maintenance runs while the app is running.
MAINTENANCE_INTERVAL = 3600
# Actions that an archived (read-only) chat rejects with 400.
WRITE_ACTIONS = ("preview", "send", "reasoning", "libraries")
# Seconds a short chat action (reasoning, edit, NEW_ naming, archive,
# delete) waits for the chat lock before failing with CHAT_BUSY: a send
# holds the lock for the whole provider call.
BUSY_TIMEOUT = 1.0


class RequestError(AppError):
    """Invalid input of an operation (malformed terms, fragment or name)."""


class ChatBusyError(AppError):
    """The chat is held by another operation (a send in progress)."""

    default_status = 409


class CodeveilService:
    """Application state and operations: configuration, chats and locks.

    Implements contract.CodeveilApi (structurally: the typed contract
    that every front end uses).

    `config` may be replaced as a whole at any time (settings.save does
    it); every operation reads the current one."""

    def __init__(self, home, config: dict, store: ChatStore = None):
        self.home = str(home)
        self.config = dict(config or {})
        self.store = store if store is not None else ChatStore(home)
        self.projects = ProjectStore(home)
        # Every token spent, apart from the chats (usage.py).
        self.usage = UsageLog(self.home, lambda: list(self.store._iter_chats()))
        self._locks = {}
        self._global_lock = threading.Lock()
        self._maintenance_lock = threading.Lock()
        self._last_maintenance = None
        # Injectable monotonic clock (tests).
        self.clock = time.monotonic
        # Seconds a short chat action waits for the chat lock (tests lower it).
        self.busy_timeout = BUSY_TIMEOUT

    # ------------------------------------------------------------------
    # State helpers
    # ------------------------------------------------------------------

    def maintain(self, force: bool = False) -> Optional[MaintenanceResult]:
        """Chat maintenance (archive and delete), at most once every
        MAINTENANCE_INTERVAL seconds unless force.
        Returns the result of ChatStore.maintain or None if it did not run."""
        with self._maintenance_lock:
            now = self.clock()
            last = self._last_maintenance
            if not force and last is not None and now - last < MAINTENANCE_INTERVAL:
                return None
            self._last_maintenance = now
            archive, delete = maintenance_days(self.config)
            try:
                # Each chat under its lock: an automatic archive (or
                # delete) must not undo, nor be undone by, a send or an
                # automatic title saving the same chat.
                return self.store.maintain(archive, delete, chat_lock=self.lock,
                                           project_ids=list(self.projects.ids()))
            except (ChatError, ProjectError, OSError):
                return None

    def lock(self, chat_id: str) -> ChatLock:
        """Per-chat lock: only one send at a time on the same chat."""
        with self._global_lock:
            return self._locks.setdefault(chat_id, threading.Lock())

    @contextlib.contextmanager
    def _short_lock(self, chat_id: str):
        """The chat lock for a short action: it waits at most BUSY_TIMEOUT
        and then raises CHAT_BUSY, so a worker never sits behind a send."""
        lock = self.lock(chat_id)
        if not lock.acquire(timeout=self.busy_timeout):
            raise ChatBusyError(ErrorCode.CHAT_BUSY, "the chat is busy: a send is in progress")
        try:
            yield
        finally:
            lock.release()

    def preloaded_terms(self) -> List[str]:
        """Personal terms from CODEVEIL_HOME/terms.txt."""
        return _read_list(Path(self.home) / "terms.txt")

    def user_names(self) -> List[str]:
        """Personal names from CODEVEIL_HOME/user.txt."""
        return _read_list(Path(self.home) / "user.txt")

    def key_configured(self, name: str) -> bool:
        """True only if the provider's key is saved, readable as far as
        known and bound to the provider's current type and baseURL."""
        if not settings_key.NAME_RE.match(name or ""):
            return False
        provider = settings_key._provider(self.config, name)
        return settings_key.key_status(self.home, name, provider)["status"] == "saved"

    # ------------------------------------------------------------------
    # Configuration and settings
    # ------------------------------------------------------------------

    def config_json(self) -> ConfigView:
        """Configuration visible to the UI, with the preloaded lists."""
        data = config_view(self.config)
        data["terms_txt"] = self.preloaded_terms()
        data["user_txt"] = self.user_names()
        data["languages"] = languages.for_config()
        for provider in data["providers"]:
            # Only a boolean: the key never leaves (not even part of it).
            provider["key_configured"] = self.key_configured(provider["name"])
        return data

    def settings_view(self) -> SettingsView:
        """Editable settings: no keys and no internal paths."""
        return settings_key.view(self)

    def save_settings(self, data: SettingsRequest) -> SaveSettingsResult:
        """Validates and writes config.json and the lists; reloads config."""
        with _write_errors(ErrorCode.SETTINGS_WRITE_FAILED, "could not write to CODEVEIL_HOME"):
            cleared = settings.save(self, data)
            return {"ok": True, "settings": self.settings_view(), "keys_cleared": cleared}

    # ------------------------------------------------------------------
    # System instructions (the "header" sent to the model)
    # ------------------------------------------------------------------

    def system_instructions_view(self) -> SystemInstructionsView:
        """Per UI language: the default template, the user's override (or
        None) and the active text. The overrides live in config.json."""
        out = {}
        for entry in available_languages():
            code = entry["code"]
            default = default_system_text(code)
            custom = custom_system_text(self.home, code)
            out[code] = {
                "default": default,
                "custom": custom,
                "active": custom if custom is not None else default,
                "missing": missing_placeholders(code, custom) if custom is not None else [],
            }
        return out

    def _instructions_language(self, language: str) -> str:
        code = str(language or "")
        if code not in {entry["code"] for entry in available_languages()}:
            raise RequestError(ErrorCode.INVALID_SETTINGS, "unknown language")
        return code

    def save_system_instructions(self, language: str, text: str) -> SystemInstructionsSaved:
        """Saves the override of a language. Blank text removes it. Never
        blocks: it returns the placeholders of the default that the text
        lacks."""
        code = self._instructions_language(language)
        text = str(text or "")
        if not text.strip():
            return self.reset_system_instructions(code)
        with _write_errors(ErrorCode.SETTINGS_WRITE_FAILED, "could not write to CODEVEIL_HOME"):
            settings.save_system_instruction(self, code, text)
        return {"ok": True, "missing": missing_placeholders(code, text)}

    def reset_system_instructions(self, language: str) -> SystemInstructionsSaved:
        """Removes the override: the default template is used again."""
        code = self._instructions_language(language)
        with _write_errors(ErrorCode.SETTINGS_WRITE_FAILED, "could not write to CODEVEIL_HOME"):
            settings.save_system_instruction(self, code, None)
        return {"ok": True, "missing": []}

    def save_key(self, data: SaveKeyRequest) -> KeyResult:
        """Writes the API key of a saved provider ({provider, key})."""
        with _write_errors(ErrorCode.SETTINGS_WRITE_FAILED, "could not write to CODEVEIL_HOME"):
            return settings_key.save_key(self, data)

    def test_connection(self, data: ConnectionTestRequest) -> ConnectionResult:
        """Minimal call to a saved provider and model ({provider, model})."""
        with _write_errors(ErrorCode.SETTINGS_WRITE_FAILED, "could not write to CODEVEIL_HOME"):
            return settings_key.check_connection(self, data)

    def confirm_key_target(self, name: str, choice: str) -> KeyResult:
        """Keeps ("keep": records the provider's current type and baseURL)
        or clears ("clear") a saved key whose target changed."""
        with _write_errors(ErrorCode.SETTINGS_WRITE_FAILED, "could not write to CODEVEIL_HOME"):
            return settings_key.confirm_key_target(self, name, choice)

    def delete_key(self, name: str) -> KeyResult:
        """Deletes the saved API key of a provider."""
        with _write_errors(ErrorCode.API_KEY_DELETE_FAILED, "could not delete the saved key"):
            return settings_key.delete_key(self, name)

    # ------------------------------------------------------------------
    # Chats
    # ------------------------------------------------------------------

    def list_chats(self) -> List[ChatListItem]:
        """Chat summaries; runs the hourly maintenance first."""
        self.maintain()
        ids = self.projects.ids()
        items = self.store.list()
        for item in items:
            item["project_id"], item["subproject_id"] = self.projects.resolve(
                item.get("project_id"), item.get("subproject_id"), ids)
        return items

    def load_chat(self, chat_id: str) -> ChatView:
        """Full view of a chat (restored turns)."""
        return self._view(self.store.load(validate_id(chat_id)))

    def last_sent(self, chat_id: str, language: Optional[str] = None) -> Optional[LastSent]:
        """The last message of the chat as it was sent (obfuscated) and the
        whole request rebuilt: {"turn", "text", "prompt"}, or None before
        the first send. ``language``: the header language, as in a send."""
        return last_sent_message(self.store.load(validate_id(chat_id)),
                                 language=language or None, home=self.home)

    def prompt_parts(self, chat_id: str, language: Optional[str] = None) -> Optional[PromptParts]:
        """Rough split of the last request into header, history, files,
        snippets and message (characters) plus the tokens its answer
        reported: {"turn", "parts", "tokens"}, or None before the first send."""
        return prompt_parts(self.store.load(validate_id(chat_id)),
                            language=language or None, home=self.home)

    def create_chat(self, data: CreateChatRequest) -> ChatView:
        """Creates and saves a chat ({title?, goal?, terms?,
        reasoning_effort?})."""
        chat = self._new_chat(data)
        self.store.save(chat)
        return self._view(chat)

    def delete_chat(self, chat_id: str) -> OkResult:
        """Under the lock: a send in progress (or the automatic title)
        would save the chat again at the end (CHAT_BUSY meanwhile)."""
        chat_id = validate_id(chat_id)
        with self._short_lock(chat_id):
            self.store.delete(chat_id)
        return {"ok": True}

    def chat_title(self, chat_id: str) -> ChatTitle:
        """Minimal view for the automatic title polling."""
        chat = self.store.load(validate_id(chat_id))
        return {"id": chat.id, "title": chat.title, "title_auto": bool(chat.title_auto)}

    def block(self, chat_id: str, block_id: str) -> BlockView:
        """Versions of one fragment of a chat."""
        chat = self.store.load(validate_id(chat_id))
        return block_view(chat, block_id)

    # ------------------------------------------------------------------
    # Draft chat (in memory until a send goes well)
    # ------------------------------------------------------------------

    def draft_preview(self, data: DraftTurnRequest) -> PreviewResult:
        """Preview on a draft chat built from the body; never saved."""
        return self._preview(self._draft_chat(data), data)

    def draft_send(self, data: DraftTurnRequest,
                   on_event: Optional[EventCallback] = None) -> Optional[SendResult]:
        """Send on a draft chat; it is saved only if the send goes well
        (send_turn_api saves at the end). If it fails, nothing is left on
        disk."""
        chat = self._draft_chat(data)
        with self.lock(chat.id):
            return self._deliver(chat, data, "send", on_event)

    # ------------------------------------------------------------------
    # Chat actions
    # ------------------------------------------------------------------

    def edit_chat(self, chat_id: str, data: EditChatRequest) -> ChatView:
        """Name and goal. Changing the name by hand cancels the pending
        automatic title. Under the lock: it does not overwrite a send in
        progress or the automatic title (auto_title.py), which only
        writes if title_auto is still set. During a send: CHAT_BUSY.
        An empty (or blank) name keeps the current one; when neither the name
        nor the goal changes nothing is saved, so `updated` does not move."""
        with self._short_lock(chat_id):
            chat = self.store.load(validate_id(chat_id))
            title = str(data.get("title") or "").strip() or chat.title
            goal = str(data.get("goal") or "")
            if title == chat.title and goal == chat.goal:
                return self._view(chat)
            if title != chat.title:
                chat.title_auto = False
            chat.title = title
            chat.goal = goal
            self.store.save(chat)
            return self._view(chat)

    def set_reasoning(self, chat_id: str, data: ReasoningRequest) -> ReasoningResult:
        """Reasoning level of the chat (composer picker): low, medium or
        high; null, "" or "default" go back to the model's default. It is
        a setting, not activity: `updated` does not move. Under the lock:
        a send in progress saves the chat at the end and would overwrite
        the new level, so it fails with CHAT_BUSY meanwhile."""
        with self._short_lock(chat_id):
            chat = self._load_active(chat_id, "reasoning")
            chat.reasoning_effort = chat_reasoning(data.get("reasoning_effort"))
            self.store.save(chat, touch=False)
            return {"ok": True, "reasoning_effort": chat.reasoning_effort}

    def set_libraries(self, chat_id: str, data: LibrariesRequest) -> LibrariesResult:
        """Library packs turned on and off by hand (Libraries panel). Like
        set_reasoning: a setting, under the lock, `updated` does not move.
        They count from the next send on; what was sent stays as it was."""
        with self._short_lock(chat_id):
            chat = self._load_active(chat_id, "libraries")
            chat.packs_on, chat.packs_off = _library_choices(data)
            self.store.save(chat, touch=False)
            return {"ok": True, "packs_on": list(chat.packs_on),
                    "packs_off": list(chat.packs_off)}

    def set_block_language(self, chat_id: str, turn_n: int, index: int,
                           language: str, variant: str) -> SegmentView:
        """Language (and variant) chosen by the user for one code block of
        an AI response: "" is plain text. Stored per block in the turn
        (Turn.meta["block_languages"]) and applied on every view; the
        block is restored again from the stored obfuscated text (no
        network). A display setting, not activity: `updated` does not
        move. Under the lock (CHAT_BUSY during a send); an archived chat
        is read-only. INVALID_BLOCK_LANGUAGE for an unknown language or
        variant, or a turn/index that is not an AI code block."""
        language = language if isinstance(language, str) else None
        variant = variant if isinstance(variant, str) else None
        if not valid_choice(language, variant):
            raise RequestError(ErrorCode.INVALID_BLOCK_LANGUAGE,
                               "invalid block language: %r / %r" % (language, variant))
        with self._short_lock(chat_id):
            chat = self.store.load(validate_id(chat_id))
            if chat.archived:
                raise archived_error()
            turn = next((item for item in chat.turns
                         if item.n == turn_n and item.role == "response"), None)
            segments = split_segments(turn.text or "") if turn is not None else []
            if (isinstance(index, bool) or not isinstance(index, int)
                    or not 0 <= index < len(segments) or segments[index]["type"] != "code"):
                raise RequestError(ErrorCode.INVALID_BLOCK_LANGUAGE,
                                   "no AI code block %r in turn %r" % (index, turn_n))
            meta = turn.meta if isinstance(turn.meta, dict) else {}
            choices = meta.get(BLOCK_LANGUAGES_KEY)
            choices = dict(choices) if isinstance(choices, dict) else {}
            choices[str(index)] = {"language": language, "variant": variant}
            meta[BLOCK_LANGUAGES_KEY] = choices
            turn.meta = meta
            self.store.save(chat, touch=False)
            segment, _, warnings = restore_block(
                segments[index], index, chat.mapping, BlockContext.for_chat(chat, turn))
            return {"ok": True, "segment": segment, "warnings": warnings}

    def pull_request(self, link: str, language: str = "") -> PullRequestView:
        """Snippets of a GitHub pull request or compare link, read with the
        user's `gh` (pr_review.py), and the review message in the UI
        language: {message, fragments: [{filename, label, code}], skipped:
        [{path, reason}], files}. Nothing is sent: the composer puts the
        snippets in the box and sends them like any other code."""
        from . import pr_review
        from .chat.template import pr_review_request

        review = pr_review.fetch_review(link)
        return {
            "message": pr_review_request(language or None),
            "fragments": review.fragments,
            "skipped": review.skipped,
            "files": review.files,
        }

    def preview(self, chat_id: str, data: TurnRequest) -> PreviewResult:
        """What would be sent ({message, fragments}), without sending."""
        return self._preview(self._edited(self._load_active(chat_id, "preview"), data), data)

    def send(self, chat_id: str, data: TurnRequest,
             on_event: Optional[EventCallback] = None) -> Optional[SendResult]:
        """Sends a turn ({message, fragments, provider?, model?, force?}).
        A send takes a while: it is serialized per chat and the chat is
        reloaded under the lock. With "edit_from": n the send replaces
        message n: that message and everything after it are dropped first
        (rewind.py), and only saved if the send goes well."""
        with self.lock(chat_id):
            chat = self._edited(self._load_active(chat_id, "send"), data)
            return self._deliver(chat, data, "send", on_event)

    def message_source(self, chat_id: str, turn: int) -> MessageSource:
        """Message ``turn`` as the user wrote it and the snippets sent with
        it (real code), to edit it or fork from it in the composer."""
        return message_source(self.store.load(validate_id(chat_id)), _turn_number(turn))

    @staticmethod
    def _edited(chat, data: dict):
        """The chat rewound to before data["edit_from"], if given (in memory)."""
        if data.get("edit_from") is not None:
            rewind(chat, _turn_number(data.get("edit_from")))
        return chat

    def resolve_new(self, chat_id: str, data: ResolveNewRequest) -> ResolveNewResult:
        """Without real_name: ignore the NEW_ (resolved_new). With
        real_name: name it with its real name in the chat map (naming.py).
        Naming a NEW_ changes the map: during a send it fails with
        CHAT_BUSY so that the send's save does not overwrite it."""
        with self._short_lock(chat_id):
            chat = self._load_active(chat_id, "resolve-new")
            name = str(data.get("name") or "").strip()
            if not name or "/" in name or "\\" in name or ".." in name:
                raise RequestError(ErrorCode.INVALID_NAME, "invalid name")
            if "real_name" in data:
                real = name_new(chat, name, str(data.get("real_name") or ""))
                self.store.save(chat)
                return {"ok": True, "real_name": real}
            if name not in chat.resolved_new:
                chat.resolved_new.append(name)
            self.store.save(chat)
            return {"ok": True}

    # ------------------------------------------------------------------
    # Projects and subprojects (local organization; never sent to the AI)
    # ------------------------------------------------------------------

    def list_projects(self) -> List[ProjectView]:
        """Every project with its subprojects, in creation order."""
        return [_project_view(project) for project in self.projects.list()]

    def create_project(self, data: NameRequest) -> ProjectView:
        return _project_view(self.projects.create_project(data.get("name")))

    def rename_project(self, project_id: str, data: NameRequest) -> ProjectView:
        self.projects.rename_project(project_id, data.get("name"))
        return next(p for p in self.list_projects() if p["id"] == project_id)

    def delete_project(self, project_id: str) -> OkResult:
        """Deletes the project and its subprojects; never a chat. Its chats
        are read as having no project from now on (ProjectStore.resolve)."""
        self.projects.delete_project(project_id)
        return {"ok": True}

    def create_subproject(self, project_id: str, data: NameRequest) -> SubprojectView:
        return _subproject_view(self.projects.create_subproject(project_id, data.get("name")))

    def rename_subproject(self, subproject_id: str, data: NameRequest) -> SubprojectView:
        return _subproject_view(self.projects.rename_subproject(subproject_id, data.get("name")))

    def delete_subproject(self, subproject_id: str) -> OkResult:
        """Deletes the subproject; its chats stay directly in the project."""
        self.projects.delete_subproject(subproject_id)
        return {"ok": True}

    def move_chat(self, chat_id: str, data: MoveChatRequest) -> ChatPlace:
        """Puts the chat in a project (and subproject), or in none. Allowed
        on archived chats too: organizing is not editing. Not activity:
        `updated` does not move. Under the lock (CHAT_BUSY during a send,
        whose final save would undo the move)."""
        project_id, subproject_id = self._place(data, strict=True)
        chat_id = validate_id(chat_id)
        with self._short_lock(chat_id):
            chat = self.store.load(chat_id)
            if (chat.project_id, chat.subproject_id) != (project_id, subproject_id):
                chat.project_id, chat.subproject_id = project_id, subproject_id
                self.store.save(chat, touch=False)
            return {"ok": True, "project_id": project_id, "subproject_id": subproject_id}

    def _place(self, data: dict, strict: bool):
        """(project_id, subproject_id) of a request. strict: an unknown id is
        PROJECT_NOT_FOUND / SUBPROJECT_NOT_FOUND; otherwise it falls back like
        a chat file does (a draft whose project was deleted meanwhile)."""
        project_id = str(data.get("project_id") or "") or None
        subproject_id = str(data.get("subproject_id") or "") or None
        ids = self.projects.ids()
        resolved = self.projects.resolve(project_id, subproject_id, ids)
        if strict:
            if project_id and resolved[0] is None:
                raise ProjectError(ErrorCode.PROJECT_NOT_FOUND, "project does not exist",
                                   status=404)
            if subproject_id and resolved[1] is None:
                raise ProjectError(ErrorCode.SUBPROJECT_NOT_FOUND,
                                   "subproject does not exist", status=404)
        return resolved

    def _view(self, chat) -> ChatView:
        """chat_view with the project and subproject as they really stand."""
        view = chat_view(chat, self.config)
        view["project_id"], view["subproject_id"] = self.projects.resolve(
            chat.project_id, chat.subproject_id)
        return view

    def archive(self, chat_id: str) -> ArchiveResult:
        """Archiving does not count as activity. Under the lock (CHAT_BUSY
        during a send): the send's final save would undo it."""
        chat_id = validate_id(chat_id)
        with self._short_lock(chat_id):
            chat = self.store.load(chat_id)
            if not chat.archived:
                chat.archive()
                self.store.save(chat, touch=False)
            return _archive_view(chat)

    def unarchive(self, chat_id: str) -> ArchiveResult:
        """Unarchiving counts as activity (so maintenance does not archive
        it again right away). Under the lock, like archive."""
        chat_id = validate_id(chat_id)
        with self._short_lock(chat_id):
            chat = self.store.load(chat_id)
            chat.unarchive()
            self.store.save(chat)
            return _archive_view(chat)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _load_active(self, chat_id: str, action: str):
        """Loads a chat; an archived chat is read-only for WRITE_ACTIONS."""
        chat = self.store.load(validate_id(chat_id))
        if action in WRITE_ACTIONS and chat.archived:
            raise archived_error()
        return chat

    def _new_chat(self, data: dict):
        """New chat in memory (not saved). A chat without a title keeps
        the provisional one and `title_auto` (automatic title on the
        first send, auto_title.py). reasoning_effort: the level chosen in
        the composer before the chat existed (invalid: ChatError)."""
        terms = data.get("terms")
        if terms is not None and not isinstance(terms, list):
            raise RequestError(ErrorCode.INVALID_TERMS, "invalid terms")
        title = str(data.get("title") or "").strip()
        auto = not title
        chat = self.store.create(
            NEW_CHAT_TITLE if auto else title,
            str(data.get("goal") or ""),
            [str(t) for t in (terms or [])],
        )
        chat.title_auto = auto
        chat.reasoning_effort = chat_reasoning(data.get("reasoning_effort"))
        chat.packs_on, chat.packs_off = _library_choices(data)
        chat.project_id, chat.subproject_id = self._place(data, strict=False)
        return chat

    def _draft_chat(self, data: dict):
        """Draft chat: terms and reasoning level of the body, provisional and
        automatic title (title and goal of the body are ignored). With
        "fork": {"chat_id", "before"} it starts with the history of that
        chat before message "before" (rewind.fork_copy)."""
        data = dict(data)
        data.pop("title", None)
        data.pop("goal", None)
        chat = self._new_chat(data)
        fork = data.get("fork")
        if fork is not None:
            if not isinstance(fork, dict):
                raise RequestError(ErrorCode.INVALID_TURN, "invalid fork")
            source = self.store.load(validate_id(str(fork.get("chat_id") or "")))
            fork_copy(source, _turn_number(fork.get("before")), chat)
            if not data.get("project_id"):
                chat.project_id, chat.subproject_id = self.projects.resolve(
                    source.project_id, source.subproject_id)
        return chat

    def _preview(self, chat, data: dict) -> PreviewResult:
        result = preview_turn_api(
            chat,
            str(data.get("message") or ""),
            _fragments(data),
            Options(),
            language=str(data.get("language") or "") or None,
            home=self.home,
            pr_review=data.get("pr_review") if isinstance(data.get("pr_review"), dict) else None,
        )
        return api_preview_view(result)

    def _deliver(self, chat, data: dict, action: str,
                 on_event: Optional[EventCallback]) -> Optional[SendResult]:
        """Send, plain or live. Live (on_event given): progress events
        while the model answers, then "done" with the send view. An error
        before the first event raises; after it, it is reported as an
        "error" event and None is returned (the send is not saved, just
        like without streaming)."""
        if on_event is None:
            return _send_view(chat, self._send_api(chat, data, action))
        started = []

        def progress(kind: str, payload: dict) -> None:
            if not started:
                started.append(True)
            on_event(kind, payload)

        try:
            result = self._send_api(chat, data, action, on_progress=progress)
        except AppError as error:
            if not started:
                raise
            on_event(LiveEvent.ERROR.value, {"error": error.payload()})
            return None
        except Exception:
            if not started:
                raise
            on_event(LiveEvent.ERROR.value, {
                "error": error_payload(ErrorCode.INTERNAL_ERROR, "internal error"),
            })
            return None
        view = _send_view(chat, result)
        on_event(LiveEvent.DONE.value, {"result": view})
        return view

    def _findings_reviewed(self, chat, data: dict) -> bool:
        """A forced send only covers the leak findings the user reviewed
        (`reviewed_errors`, the error list of the preview they accepted).
        The turn is composed again here, on the chat about to be sent (the
        caller holds its lock): when it finds anything that is not in that
        list, force is dropped and the send gets the normal leak rejection,
        so the UI shows the review again. Without the list nothing is
        covered.

        The errors only name the kind of leak ("email in the output"), so
        the findings (`reviewed_findings`, one fingerprint per leaked
        value) are compared too: a new email in a turn whose review already
        showed another one is not covered. Without that list no finding is
        covered."""
        reviewed = data.get("reviewed_errors")
        if not isinstance(reviewed, (list, tuple)):
            return False
        findings = data.get("reviewed_findings")
        if not isinstance(findings, (list, tuple)):
            findings = ()
        check = preview_turn_api(
            chat,
            str(data.get("message") or ""),
            _fragments(data),
            Options(),
            language=str(data.get("language") or "") or None,
            home=self.home,
        )
        if check.blocking:
            # Round-trip failure: never forced (the send raises it again).
            return False
        if not set(check.report.errors) <= {str(item) for item in reviewed}:
            return False
        return set(check.report.findings) <= {str(item) for item in findings}

    def _send_api(self, chat, data: dict, action: str, on_progress=None):
        """Send; on the first send of a chat with a pending automatic
        title, it also requests the title in parallel (auto_title.py)."""
        force = bool(data.get("force")) and self._findings_reviewed(chat, data)
        title = None
        if (action == "send" and chat.title_auto and (not chat.turns or data.get("fork"))
                and auto_title_enabled(self.config)):
            title = AutoTitle(self.store, self.lock(chat.id), chat.id,
                              on_usage=lambda provider, model, tokens:
                              self._record_usage(provider, model, tokens, "title"))
        ok = False
        try:
            result = send_turn_api(
                chat,
                str(data.get("message") or ""),
                _fragments(data),
                Options(),
                self.config,
                self.home,
                provider=str(data.get("provider") or "") or None,
                model=str(data.get("model") or "") or None,
                force=force,
                store=self.store,
                on_progress=on_progress,
                title=title,
                language=str(data.get("language") or "") or None,
                pr_review=data.get("pr_review") if isinstance(data.get("pr_review"), dict) else None,
            )
            ok = result.ok
            if result.tokens:
                self._record_usage(result.provider, result.model, result.tokens, "send")
        finally:
            if title is not None:
                title.finish(ok)
        return result

    def _record_usage(self, provider, model, tokens, kind: str) -> None:
        """Adds a call to the usage log; a failure never breaks a send."""
        try:
            self.usage.record(provider, model, tokens, kind)
        except OSError:
            pass

    def usage_summary(self) -> UsageSummary:
        """Tokens spent per model and in total, from the usage log (every
        call ever made, whatever happened to its chat later)."""
        return self.usage.summary()


def start_service(home=None, allow_temp: bool = False) -> CodeveilService:
    """Startup of a front end: reads CODEVEIL_HOME/config.json (home
    defaults to CODEVEIL_HOME or ~/.codeveil), checks the location of
    CODEVEIL_HOME (check_paths raises ChatError when it is the system
    root, inside ai_root, inside a git repository or, unless allow_temp,
    inside the system Temp folder; it also creates a missing home readable
    only by the user), migrates config.json and keys.json to the current
    schema versions (migrations.migrate_home; FormatTooNew when a newer
    codeveil wrote them) and runs the chat maintenance once (archive and
    delete). Returns the service."""
    home = Path(home) if home is not None else default_home()
    check_paths(home, load_config(home).get("ai_root"), allow_temp=allow_temp)
    migrations.migrate_home(home)
    config = load_config(home)
    service = CodeveilService(home, config)
    service.maintain(force=True)
    return service


@contextlib.contextmanager
def _write_errors(code: str, message: str):
    """An OSError while touching CODEVEIL_HOME becomes a SettingsError
    with the given code and status 500."""
    try:
        yield
    except OSError as error:
        raise SettingsError(code, message, status=500) from error


def _turn_number(value) -> int:
    """A turn number from a request; RequestError(INVALID_TURN) otherwise."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise RequestError(ErrorCode.INVALID_TURN, "invalid turn number")
    return value


def _fragments(data: dict) -> list:
    """Fragment list from the body."""
    fragments = []
    for item in data.get("fragments") or []:
        if not isinstance(item, dict):
            raise RequestError(ErrorCode.INVALID_FRAGMENT, "invalid fragment")
        fragments.append(
            Fragment(
                filename=str(item.get("filename") or ""),
                code=str(item.get("code") or ""),
                label=str(item.get("label") or ""),
                mode=str(item.get("mode") or "auto"),
                variant=str(item.get("variant") if item.get("variant") is not None else "auto"),
                source=str(item.get("source") or ""),
            )
        )
    return fragments


def _library_choices(data: dict) -> tuple:
    """(packs_on, packs_off) of a request: known pack ids only; an id in
    both lists stays off (the safe side)."""
    off = packs.known_ids(data.get("packs_off"))
    on = [pack_id for pack_id in packs.known_ids(data.get("packs_on")) if pack_id not in off]
    return on, off


def _send_view(chat, result) -> SendResult:
    """Result of a send with the chat id if it went well (a freshly
    created draft needs it to open)."""
    view = api_result_view(result)
    view["chat_id"] = chat.id if result.ok else None
    return view


def _subproject_view(entry) -> SubprojectView:
    return {"id": entry["id"], "name": entry["name"], "created": entry["created"],
            "updated": entry["updated"]}


def _project_view(entry) -> ProjectView:
    view = _subproject_view(entry)
    view["subprojects"] = [_subproject_view(sub) for sub in entry.get("subprojects", [])]
    return view


def _archive_view(chat) -> ArchiveResult:
    return {"ok": True, "status": chat.status, "archived_at": chat.archived_at}


def _read_list(path: Path) -> list:
    """Text lines of a local list, without empty ones or comments."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    lines = []
    for line in text.split("\n"):
        line = line.strip()
        if line and not line.startswith("#"):
            lines.append(line)
    return lines
