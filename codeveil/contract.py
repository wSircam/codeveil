"""Typed contract of the application API (service.CodeveilService).

`CodeveilApi` is the transport-agnostic API that every front end uses:
the desktop app calls it in process. The TypedDicts below
describe the plain dicts the API accepts and returns. They are derived
from what the code builds (chat/views.py, chat/chats.py, service.py,
configuration/settings_key.py, chat/live.py): nothing here changes them.

Typing notes (standard library typing only): optional keys
are declared in a `total=False` base class and the keys that are always
present in a `total=True` subclass. A key that is always present but
may be null is typed Optional[...].

Live sends report through an `on_event(kind, data)` callback. `kind` is
the plain string value of a `LiveEvent` member and `data` is one of the
LiveEvent payloads: zero or more "reasoning"/"text" deltas, then exactly
one "done" ({"result": <SendResult>}) or one "error" ({"error":
<ErrorPayload>}).
"""

from __future__ import annotations

import enum
from typing import (
    Any,
    Callable,
    ContextManager,
    Dict,
    List,
    Literal,
    Optional,
    Protocol,
    TypedDict,
    Union,
    runtime_checkable,
)


# ----------------------------------------------------------------------
# Errors
# ----------------------------------------------------------------------


class _ErrorPayloadOptional(TypedDict, total=False):
    # Codeveil errors: optional values for the translated message.
    params: Dict[str, Any]
    # Provider HTTP errors (code "provider_error"): HTTP status or None.
    status: Optional[int]


class ErrorPayload(_ErrorPayloadOptional):
    """Error object ({code, message, params?}) of errors.py. A provider
    HTTP error carries `status` instead of `params` and the provider body
    verbatim in `message`."""

    code: str
    message: str


# ----------------------------------------------------------------------
# Configuration and settings
# ----------------------------------------------------------------------


class ModelView(TypedDict):
    """A model for the UI (config.model_for_page)."""

    id: str
    name: str
    reasoning_display: str
    reasoning_effort: str


class DefaultModelView(TypedDict):
    """default_model as the UI sees it; the values come unchecked from
    config.json."""

    provider: Optional[str]
    model: Optional[str]


class ProviderView(TypedDict):
    """Provider in the config view: no baseURL and no key."""

    name: str
    type: str
    models: List[ModelView]
    key_configured: bool


class VariantView(TypedDict):
    id: str
    # i18n key of the display name: variant.<language>.<id>.
    name_key: str


class LanguageView(TypedDict):
    id: str
    extensions: List[str]
    # i18n key of the display name: language.<id>.
    name_key: str
    # Fence tag id the AI is asked to use (```kotlin).
    tag: str
    # Declared variants besides the generic one (variant.generic).
    variants: List[VariantView]


class ConfigView(TypedDict):
    """config_json(): the configuration visible to the UI."""

    teams: List[Any]
    providers: List[ProviderView]
    default_model: Optional[DefaultModelView]
    auto_title: bool
    terms_txt: List[str]
    user_txt: List[str]
    languages: List[LanguageView]


KeyStatusValue = Literal["saved", "not_configured", "unreadable", "target_changed"]
KeyStorage = Literal["keyring", "file", ""]


class KeyStatus(TypedDict):
    """Whether the API key of a provider is saved, and where; never the key."""

    status: KeyStatusValue
    storage: KeyStorage


class SettingsProviderView(TypedDict):
    name: str
    type: str
    baseURL: str
    models: List[ModelView]
    max_tokens: Optional[Union[int, float]]
    timeout: Optional[Union[int, float]]
    # Ask for streamed answers (false: the provider entry turned it off).
    stream: bool
    key: KeyStatus


class SystemInstructionsEntry(TypedDict):
    """One language of system_instructions_view()."""

    default: str
    custom: Optional[str]
    active: str
    # Placeholders of the default that the custom text lacks.
    missing: List[str]


SystemInstructionsView = Dict[str, SystemInstructionsEntry]


class SystemInstructionsSaved(TypedDict):
    ok: bool
    missing: List[str]


class SettingsView(TypedDict):
    """settings_view(): editable settings, without keys or paths. The
    numeric values come from config.json as they are (Any)."""

    providers: List[SettingsProviderView]
    default_model: Optional[DefaultModelView]
    timeout: Any
    chat_archive_after_days: Any
    chat_delete_after_archived_days: Any
    auto_title: bool
    terms: List[str]
    user: List[str]
    orphan_keys: List[str]


class SettingsProviderInput(TypedDict, total=False):
    name: str
    type: str
    baseURL: str
    # Model ids (str) or model objects ({id, name, reasoning_*}).
    models: List[Any]
    max_tokens: Union[int, float, None]
    timeout: Union[int, float, None]
    # Default true; false turns streaming off for this provider.
    stream: bool


class SettingsRequest(TypedDict, total=False):
    """Body of save_settings (validated by configuration/settings.py)."""

    providers: List[SettingsProviderInput]
    default_model: Optional[DefaultModelView]
    timeout: Union[int, float, None]
    chat_archive_after_days: Optional[int]
    chat_delete_after_archived_days: Optional[int]
    auto_title: bool
    terms: List[str]
    user: List[str]
    # Required for each provider with a saved key whose type or baseURL
    # changes (else api_key_retarget_confirm): {name: "keep" | "clear"}.
    key_retarget: Dict[str, str]
    # A provider renamed by this save: its saved key moves to the new name.
    renamed: Dict[str, str]


class SaveSettingsResult(TypedDict):
    ok: bool
    settings: SettingsView
    # Providers whose saved key was cleared because their type or baseURL
    # changed and the request chose "clear" (key_retarget).
    keys_cleared: List[str]


class SaveKeyRequest(TypedDict, total=False):
    provider: str
    key: str


class KeyResult(TypedDict):
    """save_key(), confirm_key_target() and delete_key()."""

    ok: bool
    key: KeyStatus


class ConnectionTestRequest(TypedDict, total=False):
    provider: str
    model: str


class _ConnectionResultOptional(TypedDict, total=False):
    # Present when ok is True.
    message: str
    # Present when ok is False.
    error: ErrorPayload


class ConnectionResult(_ConnectionResultOptional):
    """test_connection(): {ok: true, message} or {ok: false, error}."""

    ok: bool


# ----------------------------------------------------------------------
# Chats
# ----------------------------------------------------------------------


class ChatListItem(TypedDict):
    """Chat summary (ChatStore.list): no code, map or names."""

    id: str
    title: str
    title_auto: bool
    status: str
    archived_at: Optional[str]
    updated: str
    n_turns: int
    n_blocks: int
    # Where the chat is organized; None: no project / directly in the project.
    project_id: Optional[str]
    subproject_id: Optional[str]


class SubprojectView(TypedDict):
    id: str
    name: str
    created: str
    updated: str


class ProjectView(TypedDict):
    """A project and its subprojects (list_projects). Names stay local:
    they never travel to the AI provider."""

    id: str
    name: str
    created: str
    updated: str
    subprojects: List[SubprojectView]


class ChatPlace(TypedDict):
    """move_chat(): where the chat stands now."""

    ok: bool
    project_id: Optional[str]
    subproject_id: Optional[str]


class TokenCounts(TypedDict):
    input: int
    output: int


class ChatTokens(TokenCounts):
    """Total tokens of a chat; partial: some call had no data."""

    partial: bool


class TextSegment(TypedDict):
    type: Literal["text"]
    text: str


# Where the language of an AI code block came from (response.block_language).
BlockLanguageSource = Literal["user", "tag", "name", "single", "lexer", "none"]


class CodeSegment(TypedDict):
    type: Literal["code"]
    # Raw fence tag as the model wrote it.
    lang: str
    name: str
    code: str
    # Language id used to restore the block; "" = plain text.
    language: str
    # Variant id ("" = generic); display only.
    variant: str
    source: BlockLanguageSource
    # True when the variant was auto-detected from the block text.
    variant_auto: bool


Segment = Union[TextSegment, CodeSegment]


class ResponseTiming(TypedDict):
    """How long the model call of a response took (milliseconds)."""

    total_ms: int
    # First piece of a streamed answer; None for a full (not streamed) call.
    first_ms: Optional[int]


class _TurnViewOptional(TypedDict, total=False):
    # Response turns only.
    segments: List[Segment]
    warnings: List[str]
    model: str
    # Response turns with valid token data only.
    tokens: TokenCounts
    # Response turns with reasoning that is not hidden only.
    reasoning: str
    # Response turns with valid timing data only.
    timing: ResponseTiming
    # Message turns that are a pull request review request: text is then
    # the user's own note (maybe empty), not the request sent to the AI.
    pr_review: bool
    # Those turns: the pull request link the user pasted (shown in the
    # chat only; it never travels), when known.
    pr_link: str


class TurnView(_TurnViewOptional):
    """A turn: the real message or the restored response."""

    n: int
    role: Literal["message", "response"]
    text: str
    # "N new, N updated, N unchanged" for messages; "" for responses.
    summary: str


class BlockSummary(TypedDict):
    block_id: str
    filename_real: str
    label: str
    version: int
    version_count: int
    deleted: bool
    # Local path the block was attached from ("" if unknown); never sent.
    source: str


class ReviewReport(TypedDict):
    """Review report (views.report_view)."""

    kept: Dict[str, List[str]]
    strings_total: int
    strings_interpolated: int
    new_in_prompt: List[str]
    plain_words_matching: List[str]
    declared_but_kept: List[str]
    errors: List[str]
    warnings: List[str]
    counts: Dict[str, int]


class ChatView(TypedDict):
    """Full chat (views.chat_view): real texts and restored responses."""

    id: str
    title: str
    title_auto: bool
    status: str
    archived_at: Optional[str]
    # None: the model's default level.
    reasoning_effort: Optional[str]
    goal: str
    terms: List[str]
    blocks: List[BlockSummary]
    turns: List[TurnView]
    tokens: Optional[ChatTokens]
    last_review: Optional[ReviewReport]
    # NEW_x -> places where it appears (file names or "mentioned in ...").
    new_pending: Dict[str, List[str]]
    # NEW_x -> "class", "function" or "property", when its kind is clear.
    new_kinds: Dict[str, str]
    # NEW_x -> real name given to it.
    new_named: Dict[str, str]
    # Tokens of calls dropped by edits ({"input", "output"}), or None.
    discarded_tokens: Optional[Dict[str, int]]
    # Real code names of the chat map, most recent first (autocomplete).
    names: List[str]
    # Library packs (chat/packs.py): turned on by the imports of the sends,
    # turned on by hand, turned off by hand.
    library_packs: List[str]
    packs_on: List[str]
    packs_off: List[str]
    # Pack id -> names of that pack the code of the chat also uses.
    library_conflicts: Dict[str, List[str]]
    # Where the chat is organized; None: no project / directly in the project.
    project_id: Optional[str]
    subproject_id: Optional[str]


class ChatTitle(TypedDict):
    """chat_title(): minimal view for the automatic title polling."""

    id: str
    title: str
    title_auto: bool


class BlockChange(TypedDict):
    type: Literal["same", "added", "removed", "skip"]
    text: str


class BlockVersion(TypedDict):
    n: int
    turn: int
    # Human message number (1, 2, ...); 0 if not found.
    message: int
    code: str
    sent: str
    # None for the first version.
    changes: Optional[List[BlockChange]]


class BlockView(TypedDict):
    """block(): versions of one fragment of a chat."""

    block_id: str
    filename_real: str
    label: str
    # The file's alias and language id (local; for the compare window).
    alias: str
    language: str
    deleted: bool
    versions: List[BlockVersion]


class OkResult(TypedDict):
    ok: bool


class ReasoningResult(TypedDict):
    ok: bool
    reasoning_effort: Optional[str]


class LibrariesResult(TypedDict):
    """set_libraries(): the packs turned on and off by hand, as saved."""

    ok: bool
    packs_on: List[str]
    packs_off: List[str]


class _ResolveNewResultOptional(TypedDict, total=False):
    # Present only when the request named the NEW_ (real_name given).
    real_name: str


class ResolveNewResult(_ResolveNewResultOptional):
    ok: bool


class SegmentView(TypedDict):
    """set_block_language(): the code segment restored again with the
    chosen language, and the warnings of that block only."""

    ok: bool
    segment: CodeSegment
    warnings: List[str]


class ArchiveResult(TypedDict):
    """archive() and unarchive()."""

    ok: bool
    status: str
    archived_at: Optional[str]


class MaintenanceResult(TypedDict):
    """ChatStore.maintain(): ids archived and deleted."""

    archived: List[str]
    deleted: List[str]


# ----------------------------------------------------------------------
# Requests (bodies). Every key is optional: the service applies defaults.
# ----------------------------------------------------------------------


class FragmentInput(TypedDict, total=False):
    filename: str
    code: str
    # "auto" by default.
    mode: str
    # "" (generic), a variant declared by the file's language or "auto"
    # (detected from the code; the default).
    variant: str
    # Local only: tells blocks with the same file name apart ("" none;
    # the UI uses the shortest folder suffix, "groups/adapter").
    label: str
    # Local path of the attached file: identifies it when attached again.
    # Stored in the chat, never sent to the AI.
    source: str


class CreateChatRequest(TypedDict, total=False):
    title: str
    goal: str
    terms: List[str]
    reasoning_effort: Optional[str]
    # Project (and subproject) the new chat starts in.
    project_id: Optional[str]
    subproject_id: Optional[str]


class NameRequest(TypedDict, total=False):
    """Body of create/rename of a project or subproject."""

    name: str


class MoveChatRequest(TypedDict, total=False):
    # None or "": no project. subproject_id needs project_id.
    project_id: Optional[str]
    subproject_id: Optional[str]


class EditChatRequest(TypedDict, total=False):
    title: str
    goal: str


class ReasoningRequest(TypedDict, total=False):
    # low, medium or high; None, "" or "default": the model's default.
    reasoning_effort: Optional[str]


class LibrariesRequest(TypedDict, total=False):
    # Ids of the library packs turned on and off by hand (unknown ids are
    # dropped; an id in both lists stays off).
    packs_on: List[str]
    packs_off: List[str]


class BlockLanguageRequest(TypedDict):
    """Arguments of set_block_language (after the chat id)."""

    # Response turn number (TurnView.n).
    turn: int
    # Index of the code segment in TurnView.segments.
    index: int
    # Registered language id, or "" for plain text.
    language: str
    # "" (generic) or a variant declared by the language; "" with plain text.
    variant: str


class TurnRequest(TypedDict, total=False):
    """Body of preview and send."""

    message: str
    fragments: List[FragmentInput]
    provider: str
    model: str
    # Send even with leaks detected, but only the ones in reviewed_errors.
    force: bool
    # The "errors" of the preview the user accepted. A forced send whose
    # turn now has any other error is rejected as if it was not forced.
    reviewed_errors: List[str]
    # Set when the message is a pull request review request: {"note": the
    # user's own words around the link, "link": the link itself (optional)}.
    # The chat shows both; neither goes to the AI.
    pr_review: Dict[str, str]
    # The "findings" of that preview. A forced send whose turn now has a
    # finding not in this list (a new leak, even of an already reviewed
    # kind) is rejected the same way. Missing: no finding is covered.
    reviewed_findings: List[str]
    # UI language of the system instructions (default and unknown: English).
    language: str
    # Edit: this send replaces message turn n (it and everything after it
    # are dropped when the send is saved).
    edit_from: int


class DraftTurnRequest(TurnRequest, total=False):
    """Body of draft_preview and draft_send: the turn plus the chat
    settings of the draft (title and goal are ignored)."""

    terms: List[str]
    reasoning_effort: Optional[str]
    # Library packs turned on and off by hand before the first send.
    packs_on: List[str]
    packs_off: List[str]
    # Project (and subproject) the draft is saved in; a fork without them
    # keeps the place of the chat it comes from.
    project_id: Optional[str]
    subproject_id: Optional[str]
    # Fork: the draft starts with the history of chat "chat_id" before its
    # message turn "before" (same map, goal, terms and snippets).
    fork: Dict[str, Any]


class UsageRow(TypedDict):
    provider: str
    model: str
    calls: int
    input: int
    output: int


class PromptParts(TypedDict):
    """prompt_parts(): rough split of the last request (characters per part:
    header, history, files, snippets, message) and the tokens its answer
    reported ({"input", "output"} or None)."""

    turn: int
    parts: Dict[str, int]
    tokens: Optional[Dict[str, int]]


class UsageSummary(TypedDict):
    """usage_summary(): tokens per model and in total, from the usage log."""

    models: List[UsageRow]
    total: Dict[str, int]
    # First time in the log (ISO UTC), "" when empty.
    since: str
    # Per local day (newest first, capped) and per month: {period, calls, input, output}.
    days: List[Dict[str, Any]]
    months: List[Dict[str, Any]]


class MessageSource(TypedDict):
    """message_source(): a message as written and its snippets (real code)."""

    text: str
    fragments: List[Dict[str, str]]


class ResolveNewRequest(TypedDict, total=False):
    name: str
    # Given: name the NEW_ with its real name; absent: ignore it.
    real_name: str


# ----------------------------------------------------------------------
# Preview and send
# ----------------------------------------------------------------------


class PromptMessage(TypedDict):
    role: str
    content: str


class LeakItem(TypedDict):
    """One leak of a preview: its kind (name, term, url, email, ip, host)
    and the leaked value as it appears in the text."""

    kind: str
    value: str


class MessagePart(TypedDict, total=False):
    """One part of a message as it travels (api.message_layout): kind is
    goal, text, pr (the pull request review request), file or unchanged.
    A file part also has alias, code (as sent) and the real name and
    label of the file (local only, never sent)."""

    kind: str
    text: str
    alias: str
    code: str
    real: str
    label: str


class LastSent(TypedDict):
    """The last message of a chat as it was sent (obfuscated)."""

    turn: int
    text: str
    # The whole request of that send (header and history), rebuilt.
    prompt: str
    # The same request in parts: the header and the {role, content} messages.
    system: str
    messages: List[Dict[str, str]]
    # The last message in parts.
    layout: List[MessagePart]


class PreviewResult(TypedDict):
    """preview() and draft_preview(): what would be sent."""

    ok: bool
    markdown: str
    system: str
    messages: List[PromptMessage]
    report: ReviewReport
    # Opaque fingerprints of the leaks found ("<kind>:<hash>", one per
    # leaked value, valid only while the app runs). A forced send passes
    # them back as reviewed_findings.
    findings: List[str]
    # The same leaks with their raw value, so the preview can point at
    # them in the text. Local only: never stored or logged.
    leaks: List[LeakItem]
    error: Optional[ErrorPayload]
    blocking: bool
    # The new message in parts.
    layout: List[MessagePart]


class RestoredResponse(TypedDict):
    """Restored AI response (response.restore_response)."""

    segments: List[Segment]
    text: str
    # NEW_x -> times it appears.
    new_names: Dict[str, int]
    warnings: List[str]


class SendResult(TypedDict):
    """send() and draft_send(); also the "done" event payload."""

    ok: bool
    report: ReviewReport
    error: Optional[ErrorPayload]
    provider: str
    model: str
    response: Optional[RestoredResponse]
    tokens: Optional[TokenCounts]
    # Id of the chat when the send went well; None otherwise.
    chat_id: Optional[str]


# ----------------------------------------------------------------------
# Live events
# ----------------------------------------------------------------------


class LiveEvent(str, enum.Enum):
    """Kinds of the live send events. The callback receives the plain
    string value (`LiveEvent.TEXT.value`), never the member."""

    REASONING = "reasoning"
    TEXT = "text"
    # The answer reached a new stage: {"stage": "thinking" | "writing"}
    # (first reasoning piece, first text piece). Sent even when the
    # reasoning itself is not shown live.
    STAGE = "stage"
    DONE = "done"
    ERROR = "error"


# Progress kinds (restored deltas) emitted while the model answers.
PROGRESS_EVENTS = (LiveEvent.REASONING, LiveEvent.TEXT)


class LiveDelta(TypedDict, total=False):
    """"reasoning" / "text": exactly one of the two keys."""

    # Text added after what was already sent.
    append: str
    # Full restored text so far (replaces what was sent).
    full: str


class PullRequestSnippet(TypedDict):
    filename: str
    # "base" or "head", then the file's folders ("head/app/src").
    label: str
    code: str


class PullRequestSkipped(TypedDict):
    path: str
    # pr_review.SKIP_*: unsupported, binary, no_diff, too_large, unreadable,
    # removed.
    reason: str


class PullRequestView(TypedDict):
    """service.pull_request: what the composer puts in the box."""
    message: str
    fragments: List[PullRequestSnippet]
    skipped: List[PullRequestSkipped]
    files: int


class LiveStage(TypedDict):
    """"stage": the answer started thinking or writing."""

    stage: Literal["thinking", "writing"]


class LiveDone(TypedDict):
    result: SendResult


class LiveError(TypedDict):
    error: ErrorPayload


LiveEventPayload = Union[LiveDelta, LiveStage, LiveDone, LiveError]

# Per-chat lock (a threading.Lock): only one send at a time per chat.
ChatLock = ContextManager[Any]

# on_event(kind, data): kind is a LiveEvent value.
EventCallback = Callable[[str, LiveEventPayload], None]


# ----------------------------------------------------------------------
# The API
# ----------------------------------------------------------------------


@runtime_checkable
class CodeveilApi(Protocol):
    """Operations of the application. Errors raise errors.AppError
    subclasses (code, message, params, status)."""

    # State helpers
    def maintain(self, force: bool = False) -> Optional[MaintenanceResult]: ...

    def lock(self, chat_id: str) -> ChatLock: ...

    def preloaded_terms(self) -> List[str]: ...

    def user_names(self) -> List[str]: ...

    def key_configured(self, name: str) -> bool: ...

    # Configuration and settings
    def config_json(self) -> ConfigView: ...

    def settings_view(self) -> SettingsView: ...

    def save_settings(self, data: SettingsRequest) -> SaveSettingsResult: ...

    def system_instructions_view(self) -> SystemInstructionsView: ...

    def save_system_instructions(self, language: str, text: str) -> SystemInstructionsSaved: ...

    def reset_system_instructions(self, language: str) -> SystemInstructionsSaved: ...

    def save_key(self, data: SaveKeyRequest) -> KeyResult: ...

    def test_connection(self, data: ConnectionTestRequest) -> ConnectionResult: ...

    def confirm_key_target(self, name: str, choice: str) -> KeyResult: ...

    def delete_key(self, name: str) -> KeyResult: ...

    # Chats
    def list_chats(self) -> List[ChatListItem]: ...

    def load_chat(self, chat_id: str) -> ChatView: ...

    def last_sent(self, chat_id: str, language: Optional[str] = None) -> Optional[LastSent]: ...

    def message_source(self, chat_id: str, turn: int) -> MessageSource: ...

    def prompt_parts(self, chat_id: str, language: Optional[str] = None) -> Optional[PromptParts]: ...

    def usage_summary(self) -> UsageSummary: ...

    def create_chat(self, data: CreateChatRequest) -> ChatView: ...

    def delete_chat(self, chat_id: str) -> OkResult: ...

    def chat_title(self, chat_id: str) -> ChatTitle: ...

    def block(self, chat_id: str, block_id: str) -> BlockView: ...

    # Draft chat
    def draft_preview(self, data: DraftTurnRequest) -> PreviewResult: ...

    def draft_send(self, data: DraftTurnRequest,
                   on_event: Optional[EventCallback] = None) -> Optional[SendResult]: ...

    # Chat actions
    def edit_chat(self, chat_id: str, data: EditChatRequest) -> ChatView: ...

    def set_reasoning(self, chat_id: str, data: ReasoningRequest) -> ReasoningResult: ...

    def set_libraries(self, chat_id: str, data: LibrariesRequest) -> LibrariesResult: ...

    def set_block_language(self, chat_id: str, turn_n: int, index: int,
                           language: str, variant: str) -> SegmentView: ...

    def preview(self, chat_id: str, data: TurnRequest) -> PreviewResult: ...

    # Pull request review (reads a GitHub link with gh; sends nothing)
    def pull_request(self, link: str, language: str = "") -> PullRequestView: ...

    def send(self, chat_id: str, data: TurnRequest,
             on_event: Optional[EventCallback] = None) -> Optional[SendResult]: ...

    def resolve_new(self, chat_id: str, data: ResolveNewRequest) -> ResolveNewResult: ...

    def archive(self, chat_id: str) -> ArchiveResult: ...

    # Projects and subprojects
    def list_projects(self) -> List[ProjectView]: ...

    def create_project(self, data: NameRequest) -> ProjectView: ...

    def rename_project(self, project_id: str, data: NameRequest) -> ProjectView: ...

    def delete_project(self, project_id: str) -> OkResult: ...

    def create_subproject(self, project_id: str, data: NameRequest) -> SubprojectView: ...

    def rename_subproject(self, subproject_id: str, data: NameRequest) -> SubprojectView: ...

    def delete_subproject(self, subproject_id: str) -> OkResult: ...

    def move_chat(self, chat_id: str, data: MoveChatRequest) -> ChatPlace: ...

    def unarchive(self, chat_id: str) -> ArchiveResult: ...
