"""Archived chats: active and archived states, maintenance (archive and
delete with simulated dates), server actions and the page.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from codeveil.chats import (
    ARCHIVED_MESSAGE,
    MARKER_NAME,
    TIME_FORMAT,
    Chat,
    ChatStore,
)
from codeveil.errors import ErrorCode
from codeveil.server import MAINTENANCE_INTERVAL, STATIC_FILES, WEB_DIR

from test_chats import build_chat
from test_server import INPUT_DOC, ServerBase

NOW = datetime(2026, 11, 21, 12, 0, 0, tzinfo=timezone.utc)


def ago(days: float) -> str:
    return (NOW - timedelta(days=days)).strftime(TIME_FORMAT)


def read_web(name: str) -> str:
    with open(os.path.join(str(WEB_DIR), name), "r", encoding="utf-8") as handle:
        return handle.read()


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
        chat = self.store.create("t", "g", "api", [])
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

    def test_deletion_respects_the_folder_marker(self):
        folder = os.path.join(self._tmp.name, "work", "x")
        os.makedirs(folder)
        with open(os.path.join(folder, MARKER_NAME), "w", encoding="utf-8") as handle:
            handle.write("other-id")
        chat_id = self.new(status="archived", archived_at=ago(31), workspace_path=folder)
        self.assertEqual(self.store.maintain(7, 30, now=NOW)["deleted"], [chat_id])
        self.assertFalse(os.path.exists(self.path(chat_id)))
        self.assertTrue(os.path.isdir(folder))

    def test_tolerates_broken_chats_and_invalid_dates(self):
        os.makedirs(os.path.join(self.home, "chats"), exist_ok=True)
        with open(self.path("20260101-000000-abcd"), "w", encoding="utf-8") as handle:
            handle.write("{broken")
        chat_id = self.new(updated="not a date")
        self.assertEqual(self.store.maintain(7, 30, now=NOW), {"archived": [], "deleted": []})
        self.assertEqual(self.store.load(chat_id).status, "active")

    def test_without_chats_folder(self):
        self.assertEqual(self.store.maintain(7, 30), {"archived": [], "deleted": []})

    def test_list_includes_status_and_date(self):
        chat_id = self.new(status="archived", updated=ago(1))
        item = self.store.list()[0]
        self.assertEqual((item["id"], item["status"], item["archived_at"]),
                         (chat_id, "archived", ago(1)))


class TestArchiveServer(ServerBase):
    def setUp(self):
        super().setUp()
        self.store = self.server.app.store

    def set_dates(self, chat_id, **fields):
        path = os.path.join(self.home, "chats", chat_id + ".json")
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        data.update(fields)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def action(self, chat_id, action, body=None, expected=200):
        status, _, data = self.post("/api/chats/%s/%s" % (chat_id, action), body or {})
        self.assertEqual(status, expected, data)
        return json.loads(data)

    def test_archive_and_unarchive(self):
        chat = self.create_chat(mode="api")
        self.set_dates(chat["id"], updated="2026-01-01T00:00:00")
        data = self.action(chat["id"], "archive")
        self.assertEqual(data["status"], "archived")
        disk = self.read_chat(chat["id"])
        self.assertEqual(disk["status"], "archived")
        self.assertTrue(disk["archived_at"])
        # Archiving does not count as activity.
        self.assertEqual(disk["updated"], "2026-01-01T00:00:00")
        data = self.action(chat["id"], "unarchive")
        self.assertEqual((data["status"], data["archived_at"]), ("active", None))
        disk = self.read_chat(chat["id"])
        self.assertIsNone(disk["archived_at"])
        # Unarchiving does: maintenance does not archive it again.
        self.assertNotEqual(disk["updated"], "2026-01-01T00:00:00")
        self.server.app.maintain(force=True)
        self.assertEqual(self.read_chat(chat["id"])["status"], "active")

    def test_old_aliases_do_not_exist(self):
        chat = self.create_chat(mode="api")
        for action in ("cerrar", "reabrir", "archivar", "desarchivar"):
            data = self.action(chat["id"], action, expected=404)
            self.assertEqual(data["error"]["code"], ErrorCode.ROUTE_NOT_FOUND)

    def test_archived_rejects_writing_with_a_clear_message(self):
        for mode in ("api", "folder"):
            chat = self.create_chat(mode=mode)
            self.action(chat["id"], "archive")
            for action in ("send", "preview", "rebuild"):
                data = self.action(chat["id"], action, INPUT_DOC, expected=400)
                self.assertEqual(data["error"]["code"], ErrorCode.CHAT_ARCHIVED, (mode, action))
                self.assertEqual(data["error"]["message"], ARCHIVED_MESSAGE, (mode, action))
            self.assertFalse(os.path.exists(self.folder_of(chat["id"])))
            self.assertEqual(self.read_chat(chat["id"])["turns"], [])

    def test_edit_when_archived(self):
        chat = self.create_chat(mode="api")
        self.action(chat["id"], "archive")
        view = self.action(chat["id"], "edit", {"title": "new", "goal": "other"})
        self.assertEqual((view["title"], view["goal"], view["status"]),
                         ("new", "other", "archived"))
        self.assertTrue(view["archived_at"])

    def test_list_and_view_with_status(self):
        chat = self.create_chat(mode="api")
        self.action(chat["id"], "archive")
        status, _, data = self.get("/api/chats")
        self.assertEqual(status, 200)
        item = json.loads(data)[0]
        self.assertEqual(item["status"], "archived")
        self.assertTrue(item["archived_at"])
        status, _, data = self.get("/api/chats/%s" % chat["id"])
        self.assertEqual(json.loads(data)["status"], "archived")

    def test_viewing_a_chat_does_not_count_as_activity(self):
        chat = self.create_chat(mode="api")
        self.set_dates(chat["id"], updated="2026-01-01T00:00:00")
        status, _, _ = self.get("/api/chats/%s" % chat["id"])
        self.assertEqual(status, 200)
        self.assertEqual(self.read_chat(chat["id"])["updated"], "2026-01-01T00:00:00")
        self.server.app.maintain(force=True)
        self.assertEqual(self.read_chat(chat["id"])["status"], "archived")

    def test_maintenance_when_listing_at_most_once_an_hour(self):
        app = self.server.app
        clock = [1000.0]
        app.clock = lambda: clock[0]
        app._last_maintenance = None
        one = self.create_chat(mode="api")
        self.set_dates(one["id"], updated="2026-01-01T00:00:00")
        self.get("/api/chats")
        self.assertEqual(self.read_chat(one["id"])["status"], "archived")
        two = self.create_chat(mode="api")
        self.set_dates(two["id"], updated="2026-01-01T00:00:00")
        clock[0] += MAINTENANCE_INTERVAL - 1
        self.get("/api/chats")
        self.assertEqual(self.read_chat(two["id"])["status"], "active")
        clock[0] += 2
        self.get("/api/chats")
        self.assertEqual(self.read_chat(two["id"])["status"], "archived")

    def test_maintenance_uses_the_config_days(self):
        chat = self.create_chat(mode="api")
        three_days_ago = (datetime.now(timezone.utc) - timedelta(days=3)).strftime(TIME_FORMAT)
        self.set_dates(chat["id"], updated=three_days_ago)
        self.server.app.maintain(force=True)
        self.assertEqual(self.read_chat(chat["id"])["status"], "active")
        self.server.app.config = dict(self.server.app.config, chat_archive_after_days=2)
        self.server.app.maintain(force=True)
        self.assertEqual(self.read_chat(chat["id"])["status"], "archived")


class TestArchivePage(unittest.TestCase):
    # These tests read the web files, which keep their old wire names and
    # Spanish texts until the frontend migration.
    def test_static_files_and_html(self):
        self.assertIn("archivados.js", STATIC_FILES)
        html = read_web("index.html")
        self.assertIn('src="/static/archivados.js"', html)
        self.assertLess(html.index("archivados.js"), html.index("app.js"))
        self.assertNotIn('id="btn-editar"', html)
        self.assertNotIn("Editar nombre y objetivo", html)
        self.assertNotIn('id="aj-dias"', html)
        for ident in ("seccion-archivados", "resumen-archivados", "lista-archivados",
                      "aviso-archivado", "btn-desarchivar", "aj-archivar", "aj-borrar",
                      "dialog-editar"):
            self.assertIn('id="%s"' % ident, html)
        self.assertIn("Chat archivado: solo lectura", html)
        # The archived section goes at the bottom of the chat list of the
        # side menu (not in the chat context), closed.
        chat_list = html[html.index('id="vista-lista"'):html.index("</nav>")]
        self.assertGreater(chat_list.index("seccion-archivados"), chat_list.index('id="lista-chats"'))
        self.assertNotIn("lista-bloques", chat_list)
        self.assertNotRegex(html, r'<details id="seccion-archivados"[^>]*\bopen\b')
        self.assertRegex(html, r'id="aj-archivar"[^>]*min="1" max="3650"')
        self.assertRegex(html, r'id="aj-borrar"[^>]*min="1" max="3650"')

    def test_archive_js(self):
        chats = read_web("chats.js")
        for text in ('"Editar"', '"Archivar"', '"Desarchivar"',
                     '"Borrar"', '"desarchivar"', '"archivar"'):
            self.assertIn(text, chats)
        self.assertNotIn('"Renombrar"', chats)
        self.assertNotIn('"Editar objetivo"', chats)
        self.assertNotIn('"abierto"', chats)
        self.assertNotIn('"cerrado"', chats)
        self.assertNotIn('"abierto"', read_web("preview.js"))
        archived = read_web("archivados.js")
        # localStorage always inside try/catch.
        for function in re.findall(r"function \w+\(\w*\) \{.*?\n\}", archived, re.S):
            if "localStorage" in function:
                self.assertIn("try {", function)
                self.assertIn("catch (e)", function)
        self.assertIn("movimientoReducido()", archived)
        settings = read_web("ajustes.js")
        self.assertIn("archivar_dias", settings)
        self.assertIn("borrar_archivados_dias", settings)

    def test_animations_only_without_reduced_motion(self):
        css = read_web("style.css")
        start = css.index("@media (prefers-reduced-motion: no-preference)")
        for selector in (".item-saliendo {", ".item-movido {", ".contador-cambio {"):
            self.assertGreater(css.index(selector), start, selector)


if __name__ == "__main__":
    unittest.main()
