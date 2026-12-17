"""Providers and their models, as cards in Settings."""

from __future__ import annotations

from PySide6.QtCore import QAbstractListModel, QByteArray, QModelIndex, Qt

from ...ui_logic.settings import (
    key_status_value,
    key_storage_value,
    model_summary,
    provider_rows,
    url_host,
)

ROLE_NAMES = (
    "name",
    "type",
    "baseUrl",
    "models",
    "hasKey",
    "host",
    "maxTokens",
    "timeout",
    "rows",
    "keyStatus",
    "modelCount",
    "keyStorage",
    "stream",
)
_FIRST_ROLE = int(Qt.ItemDataRole.UserRole) + 1


def _text_or_msg(value):
    """A Msg becomes its plain dict; anything else is kept (plain text)."""
    return value.as_dict() if hasattr(value, "as_dict") else value


def _number_text(value) -> str:
    """max_tokens / timeout as the text of an input ("" when unset)."""
    return "" if value is None or value == "" else str(value)


def model_item(model: dict) -> dict:
    """One model of a provider card: the fields of its form and its summary
    (plain text or {key, params} messages; the UI translates them)."""
    model_id = model.get("id") or ""
    name = model.get("name") or ""
    return {
        "id": model_id,
        "name": name,
        # The display name field of the form is empty when it equals the id.
        "displayName": name if name and name != model_id else "",
        "reasoningDisplay": model.get("reasoning_display") or "final",
        "reasoningEffort": model.get("reasoning_effort") or "default",
        "summary": [_text_or_msg(part) for part in model_summary(model)],
    }


def provider_item(provider: dict) -> dict:
    """The row of a SettingsProviderView, ready for QML."""
    key = provider.get("key") or {}
    status = key_status_value(key.get("status"))
    rows = [{
        "id": row["id"],
        "label": row["label"].as_dict(),
        "values": [_text_or_msg(value) for value in row["values"]],
        "status": row.get("status") or "",
    } for row in provider_rows(provider)]
    models = [model_item(model) for model in provider.get("models") or []]
    return {
        "name": provider.get("name") or "",
        "type": provider.get("type") or "openai",
        "baseUrl": provider.get("baseURL") or "",
        "host": url_host(provider.get("baseURL")),
        "maxTokens": _number_text(provider.get("max_tokens")),
        "timeout": _number_text(provider.get("timeout")),
        "stream": provider.get("stream") is not False,
        "models": models,
        "modelCount": len(models),
        "rows": rows,
        "keyStatus": status,
        "keyStorage": key_storage_value(key.get("storage")),
        "hasKey": status != "not_configured",
    }


class ProvidersModel(QAbstractListModel):
    """Providers and their models, as cards in Settings.

    Rows are keyed by provider name. set_providers() keeps the rows that
    still exist (it only emits dataChanged for them), so an open card does
    not lose its state when another change is saved.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items = []

    def roleNames(self) -> dict:
        return {
            _FIRST_ROLE + index: QByteArray(name.encode("ascii"))
            for index, name in enumerate(ROLE_NAMES)
        }

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._items)

    def data(self, index: QModelIndex, role: int = int(Qt.ItemDataRole.DisplayRole)):
        if not index.isValid() or not 0 <= index.row() < len(self._items):
            return None
        offset = role - _FIRST_ROLE
        if not 0 <= offset < len(ROLE_NAMES):
            return None
        return self._items[index.row()][ROLE_NAMES[offset]]

    def names(self) -> list:
        return [item["name"] for item in self._items]

    def item(self, name: str):
        for item in self._items:
            if item["name"] == name:
                return item
        return None

    def set_providers(self, providers) -> None:
        """Replaces the content with SettingsProviderView dicts, keeping the
        rows of providers that are still there."""
        items = [provider_item(provider) for provider in providers]
        new_names = [item["name"] for item in items]
        for row in range(len(self._items) - 1, -1, -1):
            if self._items[row]["name"] not in new_names:
                self.beginRemoveRows(QModelIndex(), row, row)
                del self._items[row]
                self.endRemoveRows()
        for position, item in enumerate(items):
            if position < len(self._items) and self._items[position]["name"] == item["name"]:
                self._items[position] = item
                index = self.index(position)
                self.dataChanged.emit(index, index)
                continue
            current = self.names()
            if item["name"] in current:
                source = current.index(item["name"])
                self.beginMoveRows(QModelIndex(), source, source, QModelIndex(), position)
                self._items.insert(position, self._items.pop(source))
                self.endMoveRows()
                self._items[position] = item
                index = self.index(position)
                self.dataChanged.emit(index, index)
            else:
                self.beginInsertRows(QModelIndex(), position, position)
                self._items.insert(position, item)
                self.endInsertRows()

    def update_key(self, name: str, info: dict) -> None:
        """New key status of a provider (after saving or deleting its key)."""
        for position, item in enumerate(self._items):
            if item["name"] != name:
                continue
            status = key_status_value(info.get("status"))
            provider = {
                "name": name, "type": item["type"], "baseURL": item["baseUrl"],
                "models": [], "key": info,
            }
            rows = provider_item(provider)["rows"]
            item["rows"] = [row for row in item["rows"] if row["id"] != "key"]
            item["rows"].append(next(row for row in rows if row["id"] == "key"))
            item["keyStatus"] = status
            item["keyStorage"] = key_storage_value(info.get("storage"))
            item["hasKey"] = status != "not_configured"
            index = self.index(position)
            self.dataChanged.emit(index, index)
            return
