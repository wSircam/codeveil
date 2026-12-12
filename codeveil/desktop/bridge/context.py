"""What every bridge receives: the service, the task runner, the shared
app state and the cross-screen event bus.

Bridges never import each other. When one screen changes something another
screen shows (a chat was sent, renamed, archived, settings saved), it emits
a signal on ``AppEvents`` and the other bridges react to it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from PySide6.QtCore import QObject, Signal


class AppEvents(QObject):
    """Cross-screen notifications. Exposed to QML as the context property
    ``events``. Payloads are plain strings or dicts (QVariant)."""

    # The chat list may have changed (created, renamed, archived, deleted).
    chatsChanged = Signal()
    # A chat was opened (id, or "" for a new draft chat).
    chatOpened = Signal(str)
    # A chat's content changed on disk (new turn, title, NEW_ naming...).
    chatChanged = Signal(str)
    # A chat was deleted.
    chatDeleted = Signal(str)
    # Settings were saved (providers, models, keys, defaults).
    settingsChanged = Signal()
    # The composer asks for a review before sending (Ctrl+Enter / eye button).
    reviewRequested = Signal()
    # A preview result is ready for the right panel (dict: PreviewResult).
    previewReady = Signal("QVariant")
    # A send started / finished for a chat id ("" while still a draft).
    sendStarted = Signal(str)
    # Emitted right after sendStarted so the timeline can show the pending
    # bubble: (chat id or "", user text, fragment labels list[str]).
    sendStartedWithText = Signal(str, str, "QVariant")
    sendFinished = Signal(str, "QVariant")
    # The obfuscated request of a send that just started, built by a preview
    # while the model answers: (chat id or "", PreviewResult dict).
    sendPreviewed = Signal(str, "QVariant")
    # The open draft is a fork of (chat id, message turn): it starts with
    # that chat's history before the message.
    forkStarted = Signal(str, int)
    # A live event during a send: (chat id, kind, payload dict).
    liveEvent = Signal(str, str, "QVariant")
    # The user dropped the bubble of a failed send (Edit): chat id or "".
    failedSendDismissed = Signal(str)


@dataclass
class BridgeContext:
    """Shared dependencies handed to every bridge."""

    service: Optional[Any]  # codeveil.service.CodeveilService (None in shell tests)
    tasks: Any  # bridge.tasks.TaskRunner
    app_state: Any  # appstate.AppState
    events: AppEvents
