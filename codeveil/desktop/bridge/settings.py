"""Settings dialog data and actions.

The rules live in codeveil.ui_logic.settings (validation, the save body built
from the last confirmed state, the save queue, the loose-field readers);
this bridge connects them to the service and to QML.

Results that QML must show as text are sent as one of three shapes, and the
QML helper SettingsText.text() turns them into a translated string:

    "plain text"                           shown as is
    {"key": ..., "params": {...}}          a Msg (translated, params may nest)
    {"code": ..., "message": ..., ...}     a service error object

Async operations report through done(tag, result); the tag is chosen by the
QML item that started the operation, so each item listens only to its own.
The API key never comes back from the service: QML only gets its status.
"""

from __future__ import annotations

import json
from collections import deque
from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot

from ... import VERSION
from ...i18n import available_languages, load_language
from ...ui_logic.errors import display_text, error_text
from ...ui_logic.messages import Msg
from ...ui_logic.settings import (
    LOOSE_FIELDS,
    REASONING_DISPLAY,
    REASONING_EFFORT,
    SETTINGS_SECTIONS,
    SETTINGS_TEXT_DELAY,
    SaveError,
    SaveQueue,
    confirmed_field_value,
    days_note_params,
    field_needs_save,
    key_placeholder_key,
    next_section,
    provider_error_field,
    read_field_value,
    section_for_error,
    with_retarget_choice,
    valid_settings_size,
    validate_model_local,
    validate_provider_local,
)
from ..models.providers import ProvidersModel

FIELDS_BY_ID = {definition["id"]: definition for definition in LOOSE_FIELDS}
DEFAULT_SIZE = {"width": 900, "height": 640}
_NUL = "\x00"
REPOSITORY_URL = "https://github.com/wSircam/codeveil"


def license_name() -> str:
    """Name of the license: the first line of the LICENSE file of the
    project ("MIT License"); "MIT" when the file is not next to the package."""
    path = Path(__file__).resolve().parents[3] / "LICENSE"
    try:
        with open(path, "r", encoding="utf-8") as handle:
            first = handle.readline().strip()
    except OSError:
        first = ""
    return first or "MIT"


def msg_text(catalog, message) -> str:
    """Translates a Msg dict ({"key", "params", "verbatim"?}); a param that
    is itself a Msg dict is translated first."""
    return display_text(catalog, message)


def text_of(catalog, value) -> str:
    """Plain text, a Msg dict or an error object -> translated text."""
    if value is None:
        return ""
    if isinstance(value, dict):
        if "key" in value or "verbatim" in value:
            return msg_text(catalog, value)
        if "code" in value or "message" in value:
            return error_text(catalog, value)
        return ""
    return str(value)


def _plain(value):
    """QML hands over QVariantMap/list objects; plain dict and list copies."""
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


class SettingsBridge(QObject):
    """Settings dialog data: providers model, defaults, network, retention,
    personal lists, language list and the write-only API key actions."""

    stateChanged = Signal()
    loadingChanged = Signal()
    # The settings could not be read (error object).
    loadFailed = Signal("QVariant")
    # (tag, result) of saveProvider, saveModel, removeProvider, removeModel,
    # saveKey, deleteKey and testConnection.
    done = Signal(str, "QVariant")
    # (field id, kind, message): kind is saving, ok, error or clear.
    fieldStatus = Signal(str, str, "QVariant")
    # The system instructions (per language) were read or changed.
    instructionsChanged = Signal()
    # A save changes the type or baseURL of providers with a saved key:
    # (token, names). QML asks Keep key / Clear key / Cancel and answers
    # with answerRetarget(token, choice).
    retargetAsked = Signal(int, "QVariantList")
    # A pending retarget question was dropped (the settings were closed).
    retargetDropped = Signal(int)

    def __init__(self, ctx=None, parent=None):
        super().__init__(parent)
        # BridgeContext: service, tasks, app_state, events (None in shell tests).
        self.ctx = ctx
        self._providers = ProvidersModel(self)
        self._view = {}
        self._queue = None
        self._changes = deque()  # changes waiting to be saved, in order
        self._saving = False
        self._save_epoch = 0  # counts started saves; a read older than the last save is stale
        self._reload_pending = False
        self._loading = False
        self._loaded = False
        self._sending = {}
        self._last_sent = {}
        self._invalid = set()
        self._catalogs = {}
        self._instructions = {}
        self._retargets = {}  # token -> (change, confirm, on_result)
        self._retarget_ids = 0
        if ctx is not None and ctx.app_state is not None:
            ctx.app_state.settingsOpenChanged.connect(self._on_open_changed)

    # -- plumbing ---------------------------------------------------------------
    def _service(self):
        return self.ctx.service if self.ctx is not None else None

    def _catalog(self):
        code = self.ctx.app_state.language if self.ctx is not None else "en"
        if code not in self._catalogs:
            self._catalogs[code] = load_language(code)
        return self._catalogs[code]

    def _emit_saved(self) -> None:
        if self.ctx is not None and self.ctx.events is not None:
            self.ctx.events.settingsChanged.emit()

    def _on_open_changed(self) -> None:
        if self.ctx.app_state.settingsOpen:
            self.reload()
        else:
            for token in list(self._retargets):
                self.answerRetarget(token, "cancel")
                self.retargetDropped.emit(token)

    # -- state read by QML -----------------------------------------------------
    @Property(QObject, constant=True)
    def providers(self):
        return self._providers

    @Property(bool, notify=loadingChanged)
    def loading(self):
        return self._loading

    @Property(bool, notify=stateChanged)
    def loaded(self):
        return self._loaded

    @Property(int, notify=stateChanged)
    def providerCount(self):
        return len(self._view.get("providers") or [])

    @Property("QVariantList", notify=stateChanged)
    def defaultChoices(self):
        """Every model of every provider: [{provider, model, label}]."""
        choices = []
        for provider in self._view.get("providers") or []:
            for model in provider.get("models") or []:
                choices.append({
                    "provider": provider["name"],
                    "model": model["id"],
                    "label": "%s / %s" % (provider["name"], model.get("name") or model["id"]),
                })
        return choices

    @Property(int, notify=stateChanged)
    def defaultIndex(self):
        """Index in defaultChoices of the default model, -1 for "first in list"."""
        default = self._view.get("default_model") or {}
        if not default.get("provider"):
            return -1
        for index, choice in enumerate(self.defaultChoices):
            if choice["provider"] == default["provider"] and choice["model"] == (
                    default.get("model") or ""):
                return index
        return -1

    def _number_text(self, key) -> str:
        value = self._view.get(key)
        return "" if value is None or value == "" else str(value)

    @Property(str, notify=stateChanged)
    def timeout(self):
        return self._number_text("timeout")

    @Property(str, notify=stateChanged)
    def archiveDays(self):
        return self._number_text("chat_archive_after_days")

    @Property(str, notify=stateChanged)
    def deleteDays(self):
        return self._number_text("chat_delete_after_archived_days")

    @Property(bool, notify=stateChanged)
    def autoTitle(self):
        return self._view.get("auto_title") is not False

    @Property(str, notify=stateChanged)
    def terms(self):
        return "\n".join(self._view.get("terms") or [])

    @Property(str, notify=stateChanged)
    def user(self):
        return "\n".join(self._view.get("user") or [])

    @Property("QStringList", notify=stateChanged)
    def orphanKeys(self):
        return list(self._view.get("orphan_keys") or [])

    @Property(str, notify=stateChanged)
    def keyStorage(self):
        """Where a key saved now would go: "keyring" or "file"."""
        return "file" if self._view.get("key_storage") == "file" else "keyring"

    # -- constants for the UI ---------------------------------------------------
    @Property(str, constant=True)
    def appVersion(self):
        return VERSION

    @Property(str, constant=True)
    def repositoryUrl(self):
        return REPOSITORY_URL

    @Property(str, constant=True)
    def licenseName(self):
        return license_name()

    @Property("QVariantList", constant=True)
    def libraryCatalog(self):
        """Every built-in library pack for the read-only Libraries page
        (chat.packs.catalog): name, ecosystem, triggers, names, verified."""
        from ...chat import packs
        return packs.catalog()

    @Property("QVariantList", constant=True)
    def sections(self):
        return list(SETTINGS_SECTIONS)

    @Property("QVariantList", constant=True)
    def languages(self):
        """[{code, name}] of the dictionaries, English first."""
        return available_languages()

    @Property("QVariantList", constant=True)
    def reasoningDisplayOptions(self):
        return [{"value": value, "labelKey": key} for value, key in REASONING_DISPLAY]

    @Property("QVariantList", constant=True)
    def reasoningEffortOptions(self):
        return [{"value": value, "labelKey": key} for value, key in REASONING_EFFORT]

    @Property(int, constant=True)
    def textDelayMs(self):
        return int(SETTINGS_TEXT_DELAY * 1000)

    # -- text -------------------------------------------------------------------
    @Slot("QVariant", result=str)
    def text(self, value) -> str:
        """Translated text of a plain string, a Msg dict or an error object."""
        return text_of(self._catalog(), _plain(value))

    @Slot(str, str, result="QVariantMap")
    def daysNoteParams(self, archive: str, delete: str) -> dict:
        return days_note_params(archive, delete)

    @Slot(str, result=str)
    def keyPlaceholderKey(self, status: str) -> str:
        return key_placeholder_key(status) or ""

    # -- navigation helpers -----------------------------------------------------
    @Slot(int, int, str, result=int)
    def nextSection(self, current: int, total: int, key: str) -> int:
        """Tab that the key leads to (ArrowLeft, Home...); -1 when it does not
        navigate."""
        target = next_section(current, total, key)
        return -1 if target is None else target

    @Slot("QVariant", result="QVariantMap")
    def sectionForError(self, error) -> dict:
        """{tab, field} of a service error that points to a loose field or to
        the providers; empty when it does not."""
        target = section_for_error(_plain(error))
        if not target:
            return {}
        return {"tab": SETTINGS_SECTIONS.index(target["section"]), "field": target["field"] or ""}

    @Slot(int, int, result="QVariantMap")
    def fitSize(self, window_width: int, window_height: int) -> dict:
        """Size of the dialog for a window of that size."""
        size = valid_settings_size(DEFAULT_SIZE, window_width, window_height)
        if size is None:
            size = {"width": max(window_width - 16, 0), "height": max(window_height - 16, 0)}
        return size

    # -- loading ------------------------------------------------------------------
    @Slot()
    def reload(self) -> None:
        """Reads the saved settings (on a worker thread)."""
        service = self._service()
        if service is None:
            return
        self.loadInstructions()
        if self._saving or self._changes:
            # A read now could install a state older than the save in flight;
            # it runs when the queue is empty.
            self._reload_pending = True
            return
        self._reload_pending = False
        self._loading = True
        self.loadingChanged.emit()
        epoch = self._save_epoch
        self.ctx.tasks.run(service.settings_view,
                           lambda view: self._on_loaded(view, epoch), self._on_load_failed)

    def _on_loaded(self, view, epoch=None) -> None:
        self._loading = False
        self.loadingChanged.emit()
        if self._saving or self._changes or (epoch is not None and epoch != self._save_epoch):
            self._reload_pending = True
            self._reload_if_idle()
            return
        service = self._service()
        self._queue = SaveQueue(view, lambda body: service.save_settings(body))
        self._sending.clear()
        self._last_sent.clear()
        self._invalid.clear()
        self._apply(view)

    def _on_load_failed(self, error) -> None:
        self._loading = False
        self.loadingChanged.emit()
        self.loadFailed.emit(error)

    # -- system instructions (the header sent to the model) -----------------------
    @Slot(str, result=str)
    def instructionText(self, language: str) -> str:
        """The text in force for a language: the user's own or the default."""
        return (self._instructions.get(language) or {}).get("active") or ""

    @Slot(str, result=bool)
    def instructionIsCustom(self, language: str) -> bool:
        return (self._instructions.get(language) or {}).get("custom") is not None

    @Slot(str, result="QStringList")
    def instructionMissing(self, language: str) -> list:
        """Placeholders of the default that the saved custom text lacks."""
        return list((self._instructions.get(language) or {}).get("missing") or [])

    @Slot()
    def loadInstructions(self) -> None:
        service = self._service()
        if service is None:
            return
        self.ctx.tasks.run(service.system_instructions_view, self._on_instructions,
                           self.loadFailed.emit)

    def _on_instructions(self, view) -> None:
        self._instructions = view
        self.instructionsChanged.emit()

    @Slot(str, str)
    def saveInstructions(self, language: str, text: str) -> None:
        """Saves the override of a language (blank text resets it)."""
        service = self._service()
        if service is not None:
            self._instructions_op(language, lambda: service.save_system_instructions(language, text))

    @Slot(str)
    def resetInstructions(self, language: str) -> None:
        service = self._service()
        if service is not None:
            self._instructions_op(language, lambda: service.reset_system_instructions(language))

    def _instructions_op(self, language, call) -> None:
        def ok(result):
            self._instructions_done(language, dict(result))

        def failed(error):
            self.done.emit("instructions", {"ok": False, "language": language, "error": error})

        self.ctx.tasks.run(call, ok, failed)

    def _instructions_done(self, language, result) -> None:
        self.loadInstructions()
        self.done.emit("instructions", {"ok": True, "language": language,
                                        "missing": list(result.get("missing") or [])})

    def _apply(self, view) -> None:
        self._view = view
        self._providers.set_providers(view.get("providers") or [])
        self._loaded = True
        self.stateChanged.emit()

    # -- saving changes ------------------------------------------------------------
    def _confirmed_provider(self, name):
        for provider in (self._queue.confirmed or {}).get("providers") or []:
            if provider.get("name") == name:
                return provider
        return None

    def _run_change(self, change, on_result) -> None:
        """Queues one change. Changes run one at a time, in the order they were
        asked for, each on top of the latest confirmed state. on_result(result)
        runs on the GUI thread with {ok, notices} or {ok False, message | error,
        field}."""
        self._changes.append((change, on_result))
        self._pump()

    def _pump(self) -> None:
        if self._saving or not self._changes:
            return
        change, on_result = self._changes.popleft()
        self._saving = True
        self._save_epoch += 1
        queue = self._queue

        def work():
            try:
                saved = queue.save(change)
            except SaveError as error:
                return {"ok": False, "local": error.message}
            return {"ok": True, "notices": saved["notice"], "confirm": saved.get("confirm")}

        def finish(result):
            self._saving = False
            on_result(result)
            self._pump()
            self._reload_if_idle()

        def on_ok(outcome):
            if outcome["ok"] and outcome.get("confirm"):
                # Nothing was written: the answer to the question resends it.
                self._saving = False
                self._ask_retarget(change, outcome["confirm"], on_result)
                self._pump()
                self._reload_if_idle()
            elif outcome["ok"]:
                self._apply(queue.confirmed)
                self._emit_saved()
                finish({"ok": True, "notices": [m.as_dict() for m in outcome["notices"]]})
            else:
                message = outcome["local"]
                finish({"ok": False, "message": message.as_dict() if isinstance(
                    message, Msg) else str(message), "field": ""})

        def on_error(error):
            finish({
                "ok": False, "message": error, "error": error,
                "field": provider_error_field(error) or "",
                "target": self.sectionForError(error),
            })

        self.ctx.tasks.run(work, on_ok, on_error)

    def _ask_retarget(self, change, confirm, on_result) -> None:
        self._retarget_ids += 1
        token = self._retarget_ids
        self._retargets[token] = (change, confirm, on_result)
        self.retargetAsked.emit(token, list(confirm.get("names") or []))

    @Slot(int, str)
    def answerRetarget(self, token: int, choice: str) -> None:
        """Answer to retargetAsked: "keep" or "clear" resends the change
        with that choice; anything else ("cancel") drops it, and the card
        gets {ok: False, cancelled: True} so it keeps its edits."""
        pending = self._retargets.pop(token, None)
        if pending is None:
            return
        change, confirm, on_result = pending
        if choice in ("keep", "clear"):
            self._run_change(with_retarget_choice(change, confirm, choice), on_result)
        else:
            on_result({"ok": False, "cancelled": True, "message": "", "field": ""})

    def _reload_if_idle(self) -> None:
        if self._reload_pending and not self._saving and not self._changes:
            self.reload()

    def _finish(self, tag):
        return lambda result: self.done.emit(tag, result)

    def _fail_now(self, tag, message, field="") -> None:
        self.done.emit(tag, {"ok": False, "message": message.as_dict(), "field": field})

    @Slot(str, str, "QVariantMap")
    def saveProvider(self, tag: str, original: str, data) -> None:
        """Saves a provider card. `original` is "" for a new provider (then
        data.models holds its first model)."""
        if self._queue is None:
            return
        data = _plain(data)
        others = [name for name in self._providers.names() if name != original]
        local = validate_provider_local(data, others, not original)
        if local:
            self._fail_now(tag, local["message"], local["field"])
            return
        self._run_change({"type": "provider", "original": original or None, "data": data},
                         self._finish(tag))

    @Slot(str, str)
    def removeProvider(self, tag: str, name: str) -> None:
        if self._queue is None:
            return
        self._run_change({"type": "remove-provider", "name": name}, self._finish(tag))

    @Slot(str, str, str, "QVariantMap")
    def saveModel(self, tag: str, provider: str, original: str, model) -> None:
        """Saves a model row of a saved provider. `original` is "" for a new one."""
        if self._queue is None:
            return
        model = _plain(model)
        saved = self._confirmed_provider(provider) or {}
        others = [m.get("id") for m in saved.get("models") or [] if m.get("id") != original]
        local = validate_model_local(model, others)
        if local:
            self._fail_now(tag, local["message"], local["field"])
            return
        self._run_change({"type": "model", "provider": provider,
                          "original": original or None, "model": model}, self._finish(tag))

    @Slot(str, str, str)
    def removeModel(self, tag: str, provider: str, model_id: str) -> None:
        if self._queue is None:
            return
        self._run_change({"type": "remove-model", "provider": provider, "id": model_id},
                         self._finish(tag))

    # -- loose fields with autosave ---------------------------------------------------
    @Slot(str, str)
    def autosaveField(self, field_id: str, text: str) -> None:
        """A number or a list typed in a field: saves it if valid and changed."""
        definition = FIELDS_BY_ID.get(field_id)
        if definition is not None and definition["kind"] in ("number", "lines"):
            self._autosave(definition, read_field_value(definition, text))

    @Slot(str, bool)
    def autosaveBool(self, field_id: str, checked: bool) -> None:
        definition = FIELDS_BY_ID.get(field_id)
        if definition is not None and definition["kind"] == "boolean":
            self._autosave(definition, {"value": bool(checked)})

    @Slot(str, str)
    def autosaveDefault(self, provider: str, model: str) -> None:
        """The default model chosen in the selector ("" provider: the first)."""
        definition = FIELDS_BY_ID["st-default"]
        text = provider + _NUL + model if provider else ""
        self._autosave(definition, read_field_value(definition, text))

    def _autosave(self, definition, read) -> None:
        if self._queue is None:
            return
        field_id = definition["id"]
        if "error" in read:
            self._invalid.add(field_id)
            self.fieldStatus.emit(field_id, "error", read["error"].as_dict())
            return
        value = read["value"]
        if not self._sending.get(field_id) and not field_needs_save(
                definition, value, self._queue.confirmed):
            if field_id in self._invalid:
                self._invalid.discard(field_id)
                self.fieldStatus.emit(field_id, "clear", {})
            return
        encoded = json.dumps(value, sort_keys=True)
        if encoded == self._last_sent.get(field_id):
            return
        self._last_sent[field_id] = encoded
        self._sending[field_id] = self._sending.get(field_id, 0) + 1
        self._invalid.discard(field_id)
        self.fieldStatus.emit(field_id, "saving", {})

        def finished(result) -> None:
            self._sending[field_id] = max(0, self._sending.get(field_id, 0) - 1)
            self._last_sent[field_id] = None
            if result.get("cancelled"):
                self.fieldStatus.emit(field_id, "clear", {})
                return
            if result["ok"]:
                self.fieldStatus.emit(field_id, "ok", {})
                return
            self._invalid.add(field_id)
            self.fieldStatus.emit(field_id, "error", result["message"])
            target = result.get("target") or {}
            if target and target.get("field") != field_id:
                # An error that points to another field (a config edited by
                # hand): the dialog also shows it in its footer.
                self.done.emit("dialog", result)

        self._run_change({"type": "field", "field": definition["key"], "value": value}, finished)

    # -- API key (write only) and connection test ----------------------------------------
    def _set_key(self, name: str, info: dict) -> None:
        """Records the new key status in the model and the confirmed state."""
        self._providers.update_key(name, info)
        confirmed = dict(self._queue.confirmed or {})
        confirmed["providers"] = [
            dict(provider, key=info) if provider.get("name") == name else provider
            for provider in confirmed.get("providers") or []]
        confirmed["orphan_keys"] = [
            orphan for orphan in confirmed.get("orphan_keys") or [] if orphan != name]
        self._queue.confirmed = confirmed
        self._view = confirmed
        self.stateChanged.emit()

    def _key_task(self, tag: str, name: str, call) -> None:
        def on_ok(result):
            self._set_key(name, result["key"])
            self._emit_saved()
            self.done.emit(tag, {"ok": True, "key": result["key"]})

        def on_error(error):
            self.done.emit(tag, {"ok": False, "message": error, "error": error})

        self.ctx.tasks.run(call, on_ok, on_error)

    @Slot(str, str, str)
    def saveKey(self, tag: str, provider: str, key: str) -> None:
        """Writes the API key of a saved provider. It is never read back."""
        service = self._service()
        if service is None or self._queue is None:
            return
        self._key_task(tag, provider,
                       lambda: service.save_key({"provider": provider, "key": key}))

    @Slot(str, str)
    def deleteKey(self, tag: str, provider: str) -> None:
        """Deletes the saved key of a provider (also of a removed one)."""
        service = self._service()
        if service is None or self._queue is None:
            return
        self._key_task(tag, provider, lambda: service.delete_key(provider))

    @Slot(str, str, str)
    def confirmKeyTarget(self, tag: str, provider: str, choice: str) -> None:
        """A key saved for another type or baseURL: "keep" binds it to the
        provider's current one, "clear" deletes it."""
        service = self._service()
        if service is None or self._queue is None:
            return
        self._key_task(tag, provider,
                       lambda: service.confirm_key_target(provider, choice))

    @Slot(str, str, str)
    def testConnection(self, tag: str, provider: str, model: str) -> None:
        """Minimal request to the saved provider; the provider error is shown
        verbatim after a translated label."""
        service = self._service()
        if service is None:
            return

        def on_ok(result):
            if result.get("ok"):
                self.done.emit(tag, {"ok": True, "provider": provider, "model": model})
            else:
                error = result.get("error") or {}
                self.done.emit(tag, {"ok": False, "message": error, "error": error})

        def on_error(error):
            self.done.emit(tag, {"ok": False, "message": error, "error": error})

        self.ctx.tasks.run(
            lambda: service.test_connection({"provider": provider, "model": model}),
            on_ok, on_error)


__all__ = ["SettingsBridge", "error_text", "msg_text", "text_of"]