"""Side menu and panel view rules.

Pure rules of the side menu, the archived list, the title and the
timeline: which menu view to show, chat ordering, archived grouping,
the menu options of each chat state and the display texts. Chats are the
dicts of the service (`id`, `title`, `title_auto`, `status`, `updated`,
`archived_at`, `draft`). Strings come back as `Msg`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .attachments import display_name
from .messages import Msg, msg

PANEL_WIDTH_MIN = 300
NEW_CHAT_TITLE = "New chat"  # provisional title the service gives before the automatic one


def is_archived(chat) -> bool:
    """True for an archived chat (isArchived)."""
    return bool(chat) and chat.get("status") == "archived"


def menu_view_for(chat, requested) -> str:
    """"list" or "context" (menuViewFor). The context only exists for a
    created chat (not the draft, which is not on disk yet)."""
    if not chat or chat.get("draft"):
        return "list"
    return "context" if requested == "context" else "list"


def sort_active(chats) -> list:
    """Active chats: latest activity (`updated`) first; on the same date
    the newest id first (byRecentActivity)."""
    return sorted(chats, key=lambda c: (c.get("updated") or "", c.get("id") or ""), reverse=True)


def sort_archived(chats) -> list:
    """Archived chats: most recently archived first (byRecentlyArchived)."""
    return sorted(chats, key=lambda c: c.get("archived_at") or "", reverse=True)


@dataclass
class ChatList:
    """The side list: active chats on top, archived ones in a collapsible
    section at the bottom. `empty_key` is the dictionary key of the note
    shown when there are no active chats; `archived_summary` is the Msg of
    the section header and `archived_visible` whether it is shown."""

    active: list
    archived: list
    empty_key: str | None
    archived_summary: Msg
    archived_visible: bool


def build_chat_list(chats) -> ChatList:
    """Splits and orders the chats (renderList + renderArchived)."""
    chats = list(chats or [])
    active = sort_active([c for c in chats if not is_archived(c)])
    archived = sort_archived([c for c in chats if is_archived(c)])
    empty = None
    if not active:
        empty = "chatList.noActive" if archived else "chatList.empty"
    return ChatList(active, archived, empty, msg("archived.summary", count=len(archived)),
                    bool(archived))


@dataclass(frozen=True)
class Title:
    """Title to show: a dictionary key (`key`, when it is the translated
    "new chat") or literal `text`."""

    text: str = ""
    key: str | None = None


def display_title(chat) -> Title:
    """The draft and any chat that still carries the provisional title (whether
    its automatic title is pending, off or failed) show the translated
    "New chat" at display time, so the stored text never reaches the UI;
    otherwise the title or the id (displayTitle)."""
    if chat.get("draft") or chat.get("title") == NEW_CHAT_TITLE:
        return Title(key="chat.new")
    return Title(text=chat.get("title") or chat.get("id") or "")


@dataclass(frozen=True)
class StatusText:
    """Second line of a list item: `message` followed by `suffix` (the
    suffix is " - <updated>" for active chats, empty for archived)."""

    message: Msg
    suffix: str = ""


def status_text(summary) -> StatusText:
    """Status line of a chat list item (statusText)."""
    if is_archived(summary):
        return StatusText(msg("chatList.archivedLine", date=summary.get("archived_at") or ""))
    return StatusText(msg("chat.status." + str(summary.get("status"))),
                      " - " + str(summary.get("updated")))


@dataclass(frozen=True)
class MenuOption:
    """An entry of a chat "..." menu: action id (edit, archive, unarchive,
    delete), label Msg and whether it is dangerous."""

    id: str
    label: Msg
    danger: bool = False


def chat_options(summary) -> list:
    """Options of the "..." menu of a chat: edit, move to a project,
    archive or unarchive depending on its status, and delete (chatOptions)."""
    archived = is_archived(summary)
    return [
        MenuOption("edit", msg("chatList.edit")),
        MenuOption("move", msg("chatList.move")),
        MenuOption("unarchive" if archived else "archive",
                   msg("chat.unarchive") if archived else msg("chatList.archive")),
        MenuOption("delete", msg("chatList.delete"), True),
    ]


def chat_menu_items(chat) -> list:
    """Options of the top-bar menu of the open chat; the draft has none
    (chatMenuItems)."""
    if not chat or chat.get("draft"):
        return []
    return chat_options(chat)


_HTML_ESCAPES = (("&", "&amp;"), ("<", "&lt;"), (">", "&gt;"), ('"', "&quot;"), ("'", "&#39;"))


def escape_html(text) -> str:
    """Escapes user text (a chat title) before it goes into rich text:
    & < > " and ' (the ampersand first)."""
    value = "" if text is None else str(text)
    for char, entity in _HTML_ESCAPES:
        value = value.replace(char, entity)
    return value


def delete_dialog_text(summary) -> Msg:
    """Text of the delete confirmation (askDeleteChat); the name is the
    title, or the translated "untitled" if it has none (a nested Msg)."""
    name = summary.get("title") or msg("chat.untitled")
    return msg("deleteDialog.text", name=name)


def title_editable(chat) -> bool:
    """Only a created, active chat can be renamed (titleEditable)."""
    return bool(chat) and not chat.get("draft") and not is_archived(chat)


def read_only(chat) -> bool:
    """An archived chat is read-only: no sending, no attaching, no preview
    (showReadOnly)."""
    return is_archived(chat)


def reasoning_picker_enabled(chat, has_models: bool) -> bool:
    """Reasoning picker is disabled without models, without a chat and in
    an archived chat (paintReasoning)."""
    return bool(has_models and chat and not is_archived(chat))


def empty_timeline_key(chat) -> str:
    """Dictionary key of the text of a chat without turns (emptyTimelineText)."""
    if chat and chat.get("status") == "archived":
        return "timeline.archivedEmpty"
    if chat and chat.get("draft"):
        return "timeline.draftEmpty"
    return "timeline.empty"


def chat_review(chat, reviews):
    """Review of the open chat: the unsaved one kept in memory (Review or a
    failed send) wins over the saved one of the last send (chatReview)."""
    if not chat:
        return None
    return (reviews or {}).get(chat.get("id")) or chat.get("last_review") or None


def fragment_label(block) -> str:
    """Name of a chat fragment in the context list: "File.kt", or
    "groups/adapter/File.kt" with the folder label that tells files with
    the same name apart (renderChatBlocks); `v<version>` is shown
    separately."""
    return display_name(block.get("filename_real"), block.get("label"))


def context_blocks(chat) -> list:
    """Non-deleted blocks of the chat for the context list."""
    return [b for b in (chat or {}).get("blocks") or [] if not b.get("deleted")]


# Share of the window that the chat column keeps when the right panel is
# dragged as wide as it goes (so the two drag handles never meet).
CHAT_KEEP_SHARE = 0.10


def panel_width_max(window_width, side_width=0) -> int:
    """The widest the right panel gets: the window less the side menu and
    a tenth of the window for the chat column (never below the minimum)."""
    keep = math.ceil(window_width * CHAT_KEEP_SHARE)
    return max(PANEL_WIDTH_MIN, math.floor(window_width - side_width - keep))


def clamp_panel_width(width, window_width, side_width=0) -> int:
    """Right panel width between the minimum and panel_width_max
    (clampPanelWidth). side_width: the side menu's width."""
    maximum = panel_width_max(window_width, side_width)
    return min(maximum, max(PANEL_WIDTH_MIN, math.floor(width + 0.5)))
