"""Archived chats: active and archived states, maintenance (archive and
delete with simulated dates) and the archive actions of the service.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone

from codeveil.chat.chats import (
    ARCHIVED_MESSAGE,
    TIME_FORMAT,
    Chat,
    ChatStore,
)
from codeveil.errors import ErrorCode
from codeveil.service import MAINTENANCE_INTERVAL

from service_base import GOLDEN_INPUT_DOC, ServiceHome
from test_chats import build_chat

NOW = datetime(2026, 11, 21, 12, 0, 0, tzinfo=timezone.utc)


def ago(days: float) -> str:
    return (NOW - timedelta(days=days)).strftime(TIME_FORMAT)


class TestStatus(unittest.TestCase):
    def load(self, **fields):
        data = json.loads(build_chat().to_json())
        data.pop("archived_at", None)
        data.update(fields)
        return Chat.from_json(json.dumps(data))

    def test_archived_keeps_its_date(self):
        chat = self.load(status="archived", archived_at="2026-11-02T00:00:00")
        self.assertEqual(chat.archived_at, "2026-11-02T00:00:00")
        self.assertTrue(chat.archived)

    def test_archived_without_date_takes_updated(self):
        chat = self.load(status="archived", updated="2026-10-01T08:00:00")
        self.assertEqual(chat.archived_at, "2026-10-01T08:00:00")

    def test_missing_or_unknown_status_is_active(self):
        self.assertEqual(self.load(status=None).status, "active")
        self.assertEqual(self.load(status="odd").status, "active")
        # An active chat never carries an archive date.
        self.assertIsNone(self.load(status="active", archived_at="x").archived_at)

    def test_archive_and_unarchive(self):
        chat = build_chat()
        chat.archive("2026-11-20T00:00:00")
        self.assertEqual((chat.status, chat.archived_at), ("archived", "2026-11-20T00:00:00"))
        chat.unarchive()
        self.assertEqual((chat.status, chat.archived_at), ("active", None))


class BaseStore(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = os.path.join(self._tmp.name, "home")
        os.makedirs(self.home)
        self.store = ChatStore(self.home)

    def path(self, chat_id):
        return os.path.join(self.home, "chats", chat_id + ".json")

    def set_dates(self, chat_id, **fields):
        """Rewrites JSON fields on disk (simulates the passing of time)."""
        with open(self.path(chat_id), "r", encoding="utf-8") as handle:
            data = json.load(handle)
        data.update(fields)
        with open(self.path(chat_id), "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def new(self, **fields):
        chat = self.store.create("t", "g", [])
        self.store.save(chat)
        if fields:
            self.set_dates(chat.id, **fields)
        return chat.id


class TestMaintenance(BaseStore):
    def test_old_active_is_archived_without_moving_updated(self):
        old = self.new(updated=ago(8))
        recent = self.new(updated=ago(6))
        result = self.store.maintain(7, 30, now=NOW)
        self.assertEqual(result, {"archived": [old], "deleted": []})
        chat = self.store.load(old)
        self.assertEqual(chat.status, "archived")
        self.assertEqual(chat.archived_at, NOW.strftime(TIME_FORMAT))
        self.assertEqual(chat.updated, ago(8))
        self.assertEqual(self.store.load(recent).status, "active")

    def test_old_archived_is_deleted(self):
        old = self.new(status="archived", archived_at=ago(31), updated=ago(40))
        recent = self.new(status="archived", archived_at=ago(29), updated=ago(40))
        result = self.store.maintain(7, 30, now=NOW)
        self.assertEqual(result, {"archived": [], "deleted": [old]})
        self.assertFalse(os.path.exists(self.path(old)))
        self.assertEqual(self.store.load(recent).status, "archived")

    def test_archived_without_date_counts_from_updated(self):
        old = self.new(status="archived", updated=ago(45))
        self.assertEqual(self.store.maintain(7, 30, now=NOW)["deleted"], [old])

    def test_very_old_active_is_archived_first(self):
        chat_id = self.new(updated=ago(400))
        self.store.maintain(7, 30, now=NOW)
        self.assertEqual(self.store.load(chat_id).status, "archived")

    def test_freshly_unarchived_is_not_archived_again(self):
        chat_id = self.new(status="archived", archived_at=ago(20), updated=ago(40))
        chat = self.store.load(chat_id)
        chat.unarchive()
        self.store.save(chat)
        result = self.store.maintain(7, 30)
        self.assertEqual(result, {"archived": [], "deleted": []})
        self.assertEqual(self.store.load(chat_id).status, "active")

    def test_configurable_days(self):
        chat_id = self.new(updated=ago(3))
        self.assertEqual(self.store.maintain(2, 30, now=NOW)["archived"], [chat_id])
        self.set_dates(chat_id, archived_at=ago(2))
        self.assertEqual(self.store.maintain(2, 1, now=NOW)["deleted"], [chat_id])

    def test_tolerates_broken_chats_and_invalid_dates(self):
        os.makedirs(os.path.join(self.home, "chats"), exist_ok=True)
        with open(self.path("20260101-000000-abcd"), "w", encoding="utf-8") as handle:
            handle.write("{broken")
        chat_id = self.new(updated="not a date")
        self.assertEqual(self.store.maintain(7, 30, now=NOW), {"archived": [], "deleted": []})
        self.assertEqual(self.store.load(chat_id).status, "active")

    def test_without_chats_folder(self):
        self.assertEqual(self.store.maintain(7, 30), {"archived": [], "deleted": []})

    def test_a_locked_chat_is_skipped_and_the_rest_is_maintained(self):
        busy = self.new(updated=ago(8))
        idle = self.new(updated=ago(8))
        gone = self.new(status="archived", archived_at=ago(31), updated=ago(40))
        locks = {chat_id: threading.Lock() for chat_id in (busy, idle, gone)}
        locks[busy].acquire()
        try:
            result = self.store.maintain(7, 30, now=NOW, chat_lock=locks.__getitem__)
        finally:
            locks[busy].release()
        self.assertEqual(result, {"archived": [idle], "deleted": [gone]})
        self.assertEqual(self.store.load(busy).status, "active")
        # Every lock taken was given back.
        self.assertFalse(any(lock.locked() for lock in locks.values()))

    def test_the_chat_is_read_again_under_its_lock(self):
        # A send saves the chat (fresh activity) between the folder listing
        # and the moment maintenance holds the lock: it is not archived and
        # the send's save is not overwritten.
        chat_id = self.new(updated=ago(8))
        lock = threading.Lock()

        def chat_lock(_chat_id):
            chat = self.store.load(chat_id)
            chat.goal = "saved by the send"
            self.store.save(chat)
            return lock

        result = self.store.maintain(7, 30, chat_lock=chat_lock)
        self.assertEqual(result, {"archived": [], "deleted": []})
        chat = self.store.load(chat_id)
        self.assertEqual((chat.status, chat.goal), ("active", "saved by the send"))

    def test_list_includes_status_and_date(self):
        chat_id = self.new(status="archived", updated=ago(1))
        item = self.store.list()[0]
        self.assertEqual((item["id"], item["status"], item["archived_at"]),
                         (chat_id, "archived", ago(1)))


class TestArchiveService(ServiceHome):
    def setUp(self):
        super().setUp()
        self.store = self.service.store

    def set_dates(self, chat_id, **fields):
        data = self.read_chat(chat_id)
        data.update(fields)
        with open(self.chat_file(chat_id), "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def test_archive_and_unarchive(self):
        chat = self.create_chat()
        self.set_dates(chat["id"], updated="2026-01-01T00:00:00")
        data = self.call(self.service.archive, chat["id"])
        self.assertEqual(data["status"], "archived")
        disk = self.read_chat(chat["id"])
        self.assertEqual(disk["status"], "archived")
        self.assertTrue(disk["archived_at"])
        # Archiving does not count as activity.
        self.assertEqual(disk["updated"], "2026-01-01T00:00:00")
        data = self.call(self.service.unarchive, chat["id"])
        self.assertEqual((data["status"], data["archived_at"]), ("active", None))
        disk = self.read_chat(chat["id"])
        self.assertIsNone(disk["archived_at"])
        # Unarchiving does: maintenance does not archive it again.
        self.assertNotEqual(disk["updated"], "2026-01-01T00:00:00")
        self.service.maintain(force=True)
        self.assertEqual(self.read_chat(chat["id"])["status"], "active")

    def test_maintenance_leaves_a_chat_in_use_alone(self):
        # The chat lock is held (a send or the automatic title): the
        # automatic archive waits for the next run instead of racing the
        # save of that operation.
        chat = self.create_chat()
        self.set_dates(chat["id"], updated="2026-01-01T00:00:00")
        lock = self.service.lock(chat["id"])
        lock.acquire()
        try:
            result = self.service.maintain(force=True)
        finally:
            lock.release()
        self.assertEqual(result["archived"], [])
        self.assertEqual(self.read_chat(chat["id"])["status"], "active")
        self.assertEqual(self.service.maintain(force=True)["archived"], [chat["id"]])
        self.assertEqual(self.read_chat(chat["id"])["status"], "archived")

    def test_archived_rejects_writing_with_a_clear_message(self):
        chat = self.create_chat()
        self.call(self.service.archive, chat["id"])
        for call in (self.service.send, self.service.preview):
            data = self.call(call, chat["id"], GOLDEN_INPUT_DOC, expected=400)
            self.assertEqual(data["error"]["code"], ErrorCode.CHAT_ARCHIVED, call)
            self.assertEqual(data["error"]["message"], ARCHIVED_MESSAGE, call)
        self.assertEqual(self.read_chat(chat["id"])["turns"], [])

    def test_edit_when_archived(self):
        chat = self.create_chat()
        self.call(self.service.archive, chat["id"])
        view = self.call(self.service.edit_chat, chat["id"], {"title": "new", "goal": "other"})
        self.assertEqual((view["title"], view["goal"], view["status"]),
                         ("new", "other", "archived"))
        self.assertTrue(view["archived_at"])

    def test_list_and_view_with_status(self):
        chat = self.create_chat()
        self.call(self.service.archive, chat["id"])
        item = self.call(self.service.list_chats)[0]
        self.assertEqual(item["status"], "archived")
        self.assertTrue(item["archived_at"])
        self.assertEqual(self.call(self.service.load_chat, chat["id"])["status"], "archived")

    def test_viewing_a_chat_does_not_count_as_activity(self):
        chat = self.create_chat()
        self.set_dates(chat["id"], updated="2026-01-01T00:00:00")
        self.call(self.service.load_chat, chat["id"])
        self.assertEqual(self.read_chat(chat["id"])["updated"], "2026-01-01T00:00:00")
        self.service.maintain(force=True)
        self.assertEqual(self.read_chat(chat["id"])["status"], "archived")

    def test_maintenance_when_listing_at_most_once_an_hour(self):
        clock = [1000.0]
        self.service.clock = lambda: clock[0]
        self.service._last_maintenance = None
        one = self.create_chat()
        self.set_dates(one["id"], updated="2026-01-01T00:00:00")
        self.call(self.service.list_chats)
        self.assertEqual(self.read_chat(one["id"])["status"], "archived")
        two = self.create_chat()
        self.set_dates(two["id"], updated="2026-01-01T00:00:00")
        clock[0] += MAINTENANCE_INTERVAL - 1
        self.call(self.service.list_chats)
        self.assertEqual(self.read_chat(two["id"])["status"], "active")
        clock[0] += 2
        self.call(self.service.list_chats)
        self.assertEqual(self.read_chat(two["id"])["status"], "archived")

    def test_maintenance_uses_the_config_days(self):
        chat = self.create_chat()
        three_days_ago = (datetime.now(timezone.utc) - timedelta(days=3)).strftime(TIME_FORMAT)
        self.set_dates(chat["id"], updated=three_days_ago)
        self.service.maintain(force=True)
        self.assertEqual(self.read_chat(chat["id"])["status"], "active")
        self.service.config = dict(self.service.config, chat_archive_after_days=2)
        self.service.maintain(force=True)
        self.assertEqual(self.read_chat(chat["id"])["status"], "archived")


if __name__ == "__main__":
    unittest.main()
