"""Side menu, top bar and chat management of the desktop app (chats bridge,
chat list model and the QML that uses them). Skips without PySide6."""

from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    import PySide6  # noqa: F401
except ImportError:  # pragma: no cover - depends on the environment
    raise unittest.SkipTest("PySide6 is not installed")

from PySide6.QtCore import QObject, Qt  # noqa: E402

from service_base import GOLDEN_INPUT_DOC, FakeProviderService, ServiceHome  # noqa: E402
from test_desktop_shell import gui_app, spin_until  # noqa: E402

from codeveil.desktop.appstate import AppState  # noqa: E402
from codeveil.desktop.bridge.chats import (  # noqa: E402
    ChatsBridge, chat_context, list_rows, place_view,
)
from codeveil.desktop.bridge.context import AppEvents, BridgeContext  # noqa: E402
from codeveil.desktop.bridge.tasks import TaskRunner  # noqa: E402
from codeveil.desktop.i18n import Translator  # noqa: E402
from codeveil.desktop.models.chat_list import ChatListModel, relative_time  # noqa: E402

def stamp(**ago) -> str:
    return (datetime.now(timezone.utc) - timedelta(**ago)).strftime("%Y-%m-%dT%H:%M:%S")


class TestRelativeTime(unittest.TestCase):

    def test_units(self):
        self.assertEqual(relative_time(stamp(seconds=5)), ("desktop.sideMenu.time.now", 0))
        self.assertEqual(relative_time(stamp(minutes=7)), ("desktop.sideMenu.time.minutes", 7))
        self.assertEqual(relative_time(stamp(hours=3)), ("desktop.sideMenu.time.hours", 3))
        self.assertEqual(relative_time(stamp(days=4)), ("desktop.sideMenu.time.days", 4))

    def test_old_or_invalid_stamps_have_no_key(self):
        self.assertEqual(relative_time(stamp(days=90)), ("", 0))
        self.assertEqual(relative_time("not a date"), ("", 0))
        self.assertEqual(relative_time(""), ("", 0))


class TestPureViews(unittest.TestCase):

    def test_place_view_maps_server_texts_to_keys(self):
        self.assertEqual(place_view("mentioned in response 2"),
                         {"key": "server.mentionedIn", "params": {"number": "2"}})
        self.assertEqual(place_view("mentioned in responses 1, 3 and 4"),
                         {"key": "server.mentionedInMany", "params": {"list": "1, 3", "last": "4"}})
        self.assertEqual(place_view("Repo.kt"), {"text": "Repo.kt"})

    def test_list_rows_orders_and_splits(self):
        chats = [
            {"id": "a", "title": "Old", "status": "active", "updated": "2026-01-01T10:00:00"},
            {"id": "b", "title": "New chat", "title_auto": True, "status": "active",
             "updated": "2026-02-01T10:00:00"},
            {"id": "c", "title": "Gone", "status": "archived",
             "archived_at": "2026-03-01T10:00:00", "updated": "2026-01-05T10:00:00"},
        ]
        active, archived, empty = list_rows(chats)
        self.assertEqual([r["chatId"] for r in active], ["b", "a"])
        self.assertTrue(active[0]["isNew"])
        self.assertNotIn("profile", active[1])
        self.assertEqual([r["chatId"] for r in archived], ["c"])
        self.assertEqual(empty, "")
        self.assertEqual(list_rows([chats[2]])[2], "chatList.noActive")
        self.assertEqual(list_rows([])[2], "chatList.empty")

    def test_chat_context_menu_follows_the_chat_state(self):
        view = {"id": "x", "title": "T", "title_auto": False, "status": "active",
                "goal": "g", "blocks": [{"block_id": "b1", "filename_real": "A.kt", "label": "x",
                                         "version": 2, "version_count": 2, "deleted": False},
                                        {"block_id": "b2", "filename_real": "B.kt", "label": "",
                                         "version": 1, "version_count": 1, "deleted": True}],
                "new_pending": {"NEW_a": ["mentioned in response 1"]}, "new_named": {"NEW_b": "Real"}}
        context = chat_context(view)
        self.assertTrue(context["titleEditable"])
        self.assertEqual(context["goal"], "g")
        self.assertNotIn("profile", context)
        self.assertNotIn("profileName", context)
        self.assertEqual([i["id"] for i in context["menuItems"]], ["edit", "move", "archive", "delete"])
        self.assertEqual(context["blocks"], [{"blockId": "b1", "name": "x/A.kt", "version": 2,
                                              "group": "snippet"}])
        self.assertEqual(context["newNamed"], [{"name": "NEW_b", "real": "Real"}])
        self.assertEqual(context["newCount"], 1)
        self.assertEqual(context["newGroups"], [{
            "group": "responses", "count": 1,
            "files": [{"place": {"key": "server.mentionedIn", "params": {"number": "1"}},
                       "names": [{"name": "NEW_a", "kind": "", "also": []}]}]}])
        view["status"] = "archived"
        archived = chat_context(view)
        self.assertFalse(archived["titleEditable"])
        self.assertEqual([i["id"] for i in archived["menuItems"]], ["edit", "move", "unarchive", "delete"])

    def test_sent_pull_request_files_are_grouped_per_file(self):
        # Owner: "Ya enviados" lists one row per pull request file, with
        # Before / After under a modified one.
        def block(block_id, name, label, version=1):
            return {"block_id": block_id, "filename_real": name, "label": label,
                    "version": version, "version_count": version, "deleted": False}
        view = {"id": "x", "title": "T", "title_auto": False, "status": "active", "blocks": [
            block("b1", "Main.kt", "head/app"),
            block("b2", "Main.kt", "base/app", 2),
            block("b3", "New.kt", "head/app"),
            block("b4", "Note.kt", ""),
        ]}
        context = chat_context(view)
        files = context["prFiles"]
        self.assertEqual([f["name"] for f in files], ["app/Main.kt", "app/New.kt"])
        self.assertEqual(files[0]["sides"], ["base", "head"])
        self.assertEqual([(i["blockId"], i["side"], i["version"]) for i in files[0]["items"]],
                         [("b2", "base", 2), ("b1", "head", 1)])
        self.assertEqual(files[1]["sides"], ["head"])
        self.assertEqual([i["blockId"] for i in files[1]["items"]], ["b3"])
        self.assertEqual(chat_context(None)["prFiles"], [])

    def test_pair_view_joins_both_sides_per_send(self):
        # A sent pull request file opens one compare window: each send that
        # changed a side is a version, each side as it stood then.
        from codeveil.desktop.bridge.chats import pair_view

        def view(label, alias, versions):
            return {"filename_real": "Main.kt", "label": label, "alias": alias, "language": "kotlin",
                    "versions": [{"n": i + 1, "turn": t, "message": m, "code": c, "sent": c + "!"}
                                 for i, (t, m, c) in enumerate(versions)]}
        base = view("base/app", "Cls1.kt", [(1, 1, "old")])
        head = view("head/app", "Cls1.kt #2", [(1, 1, "new"), (3, 2, "newer")])
        data = pair_view(base, head)
        self.assertEqual(data["name"], "app/Main.kt")
        self.assertEqual(data["alias"], "Cls1.kt #2")
        self.assertEqual(data["language"], "kotlin")
        self.assertEqual([(v["n"], v["message"]) for v in data["versions"]], [(1, 1), (2, 2)])
        self.assertEqual(data["versions"][1]["base"]["code"], "old")
        self.assertEqual(data["versions"][1]["head"]["code"], "newer")
        self.assertEqual(data["versions"][1]["head"]["sent"], "newer!")
        only = pair_view(None, head)
        self.assertIsNone(only["versions"][0]["base"])

    def test_usage_view_formats_the_rows(self):
        from codeveil.desktop.bridge.chats import usage_view
        view = usage_view({"models": [
            {"provider": "p", "model": "big", "calls": 2, "input": 9000, "output": 1000},
            {"provider": "p", "model": "small", "calls": 1, "input": 400, "output": 100}],
            "total": {"calls": 3, "input": 9400, "output": 1100}, "since": "2026-12-01T10:00:00Z"})
        self.assertEqual(view["since"], "2026-12-01")
        self.assertEqual(view["rows"][0], {"name": "p / big", "calls": 2, "input": "9.000",
                                           "output": "1.000", "total": "10.000", "share": 1.0})
        self.assertEqual(view["rows"][1]["share"], 0.05)
        self.assertEqual(view["total"]["total"], "10.500")
        self.assertEqual(usage_view({})["rows"], [])

    def test_draft_context_has_no_menu(self):
        draft = chat_context(None)
        self.assertTrue(draft["isDraft"])
        self.assertTrue(draft["isNew"])
        self.assertEqual(draft["menuItems"], [])
        self.assertEqual(draft["goal"], "")
        self.assertFalse(draft["titleEditable"])


class TestChatListModel(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        gui_app()

    def test_roles_and_rows(self):
        model = ChatListModel()
        model.set_rows([{"chatId": "a", "title": "A", "isNew": False,
                         "archived": False, "updatedAt": stamp(minutes=2), "archivedAt": ""}])
        self.assertEqual(model.rowCount(), 1)
        names = {bytes(v).decode(): k for k, v in model.roleNames().items()}
        index = model.index(0)
        self.assertEqual(model.data(index, names["chatId"]), "a")
        self.assertEqual(model.data(index, names["timeKey"]), "desktop.sideMenu.time.minutes")
        self.assertEqual(model.data(index, names["timeN"]), 2)
        self.assertIsNone(model.data(model.index(5), names["chatId"]))

    def test_later_fills_insert_move_and_remove_rows(self):
        def row(chat_id):
            return {"chatId": chat_id, "title": chat_id, "isNew": False, "archived": False,
                    "updatedAt": stamp(minutes=1), "archivedAt": ""}
        model = ChatListModel()
        model.set_rows([row("a"), row("b"), row("c")])
        names = {bytes(v).decode(): k for k, v in model.roleNames().items()}
        events = []
        model.modelReset.connect(lambda: events.append("reset"))
        model.rowsInserted.connect(lambda _p, first, _l: events.append(("insert", first)))
        model.rowsRemoved.connect(lambda _p, first, _l: events.append(("remove", first)))
        model.rowsMoved.connect(lambda *_args: events.append("move"))
        model.set_rows([row("new"), row("c"), row("a")])
        self.assertEqual([r["chatId"] for r in model.rows()], ["new", "c", "a"])
        self.assertNotIn("reset", events)
        self.assertIn(("insert", 0), events)
        self.assertNotIn("move", events)
        self.assertIn(("remove", 1), events)
        self.assertTrue(model.data(model.index(0), names["fresh"]))
        self.assertFalse(model.data(model.index(1), names["fresh"]))
        self.assertNotIn("_fresh", model.rows()[0])


class BridgeCase:
    """Bridge on a real service; mixed into a ServiceHome/FakeProviderService case."""

    @classmethod
    def setUpClass(cls):
        gui_app()

    def make_bridge(self):
        self.translator = Translator("en")
        self.app_state = AppState(self.translator)
        self.events = AppEvents()
        self.tasks = TaskRunner()
        self.addCleanup(self.tasks.wait_for_done, 5000)
        ctx = BridgeContext(self.service, self.tasks, self.app_state, self.events)
        self.bridge = ChatsBridge(ctx)
        self.opened = []
        self.events.chatOpened.connect(self.opened.append)
        self.deleted = []
        self.events.chatDeleted.connect(self.deleted.append)
        self.failures = []
        self.bridge.actionFailed.connect(lambda action, error: self.failures.append((action, error)))
        self.done = []
        self.bridge.actionDone.connect(self.done.append)
        return self.bridge

    def settle(self, predicate, timeout=5000):
        self.assertTrue(spin_until(predicate, timeout))

    def wait_idle(self, ms=150):
        self.tasks.wait_for_done(5000)
        spin_until(lambda: False, ms)


class TestChatsBridge(BridgeCase, ServiceHome):

    def setUp(self):
        super().setUp()
        self.first = self.create_chat(title="First")["id"]
        self.second = self.create_chat(title="Second")["id"]
        self.make_bridge()

    def test_initial_refresh_fills_the_models(self):
        self.settle(lambda: self.bridge.model.rowCount() == 2)
        titles = {self.bridge.model.index(i).data(Qt.ItemDataRole.UserRole + 2) for i in range(2)}
        self.assertEqual(titles, {"First", "Second"})
        self.assertEqual(self.bridge.archivedCount, 0)
        self.assertEqual(self.bridge.emptyKey, "")

    def status_of(self, chat_id):
        rows = {r["chatId"]: r for r in self.bridge.model.rows()}
        return rows[chat_id].get("working"), rows[chat_id].get("unread")

    def test_working_then_unread_until_opened(self):
        self.settle(lambda: self.bridge.model.rowCount() == 2)
        self.bridge.openChat(self.first)
        self.events.sendStarted.emit(self.second)
        self.assertEqual(self.status_of(self.second), (True, False))
        self.events.sendFinished.emit(self.second, {"ok": True})
        self.settle(lambda: self.status_of(self.second) == (False, True))
        # The open chat never gets the unread dot.
        self.events.sendStarted.emit(self.first)
        self.events.sendFinished.emit(self.first, {"ok": True})
        self.settle(lambda: self.status_of(self.first) == (False, False))
        self.bridge.openChat(self.second)
        self.assertEqual(self.status_of(self.second), (False, False))

    def test_open_chat_loads_context_and_switches_the_view(self):
        self.settle(lambda: self.bridge.model.rowCount() == 2)
        self.assertEqual(self.bridge.menuView, "list")
        self.bridge.openChat(self.first)
        self.assertEqual(self.app_state.openChatId, self.first)
        self.assertEqual(self.opened, [self.first])
        self.settle(lambda: self.bridge.current.get("chatId") == self.first)
        self.assertEqual(self.bridge.menuView, "context")
        self.assertTrue(self.bridge.current["titleEditable"])
        self.bridge.showList()
        self.assertEqual(self.bridge.menuView, "list")

    def test_new_chat_opens_a_draft_and_the_list_view(self):
        self.bridge.openChat(self.first)
        self.settle(lambda: self.bridge.menuView == "context")
        self.bridge.newChat()
        self.assertEqual(self.app_state.openChatId, "")
        self.assertEqual(self.opened[-1], "")
        self.settle(lambda: self.bridge.current.get("isDraft"))
        self.assertEqual(self.bridge.menuView, "list")

    def test_rename_and_edit_save_and_notify(self):
        self.bridge.openChat(self.first)
        self.settle(lambda: self.bridge.current.get("chatId") == self.first)
        changed = []
        self.events.chatChanged.connect(changed.append)
        self.bridge.rename("Renamed")
        self.settle(lambda: self.bridge.current.get("title") == "Renamed")
        self.assertIn(self.first, changed)
        self.assertEqual(self.read_chat(self.first)["title"], "Renamed")
        self.bridge.edit("Again", "a goal")
        self.settle(lambda: self.bridge.current.get("goal") == "a goal")
        self.assertEqual(self.bridge.current["title"], "Again")
        self.assertIn("edit", self.done)

    def test_inline_rename_failure_has_its_own_action(self):
        self.bridge.openChat(self.first)
        self.settle(lambda: self.bridge.current.get("chatId") == self.first)

        def boom(chat_id, data):
            raise RuntimeError("nope")

        self.service.edit_chat = boom
        self.bridge.rename("Renamed")
        self.settle(lambda: self.failures)
        self.assertEqual(self.failures[-1][0], "rename")
        self.failures.clear()
        self.bridge.editChat(self.first, "Dialog", "")
        self.settle(lambda: self.failures)
        self.assertEqual(self.failures[-1][0], "edit")

    def test_resolve_new_failure_names_the_row(self):
        self.bridge.openChat(self.first)
        self.settle(lambda: self.bridge.current.get("chatId") == self.first)
        failed = []
        self.bridge.newNameFailed.connect(lambda name, error: failed.append(name))

        def boom(chat_id, data):
            raise RuntimeError("nope")

        self.service.resolve_new = boom
        self.bridge.resolveNew("NEW_A", "Real")
        self.settle(lambda: failed)
        self.assertEqual(failed, ["NEW_A"])

    def test_refresh_failure_is_reported(self):
        self.settle(lambda: self.bridge.model.rowCount() == 2)

        def boom():
            raise RuntimeError("nope")

        self.service.list_chats = boom
        self.failures.clear()
        self.bridge.refresh()
        self.settle(lambda: self.failures)
        self.assertEqual(self.failures[-1][0], "refresh")

    def test_open_chat_follows_its_automatic_title(self):
        # The automatic title lands on disk and only chatsChanged is emitted (the
        # timeline poll): the open chat must not keep the stale "New chat" state,
        # or the rename field opens empty.
        auto_id = self.create_chat(title="")["id"]
        self.bridge.openChat(auto_id)
        self.settle(lambda: self.bridge.current.get("chatId") == auto_id)
        self.assertTrue(self.bridge.current["isNew"])
        chat = self.service.store.load(auto_id)
        chat.title, chat.title_auto = "Book search", False
        self.service.store.save(chat, touch=False)
        self.events.chatsChanged.emit()
        self.settle(lambda: self.bridge.current.get("title") == "Book search")
        self.assertFalse(self.bridge.current["isNew"])

    def test_unchanged_rename_keeps_the_date(self):
        self.bridge.openChat(self.first)
        self.settle(lambda: self.bridge.current.get("chatId") == self.first)
        chat = self.service.store.load(self.first)
        chat.updated = "2020-01-01T00:00:00"
        self.service.store.save(chat, touch=False)
        self.bridge.rename("First")
        self.bridge.editChat(self.first, "First", self.bridge.current["goal"])
        self.settle(lambda: "edit" in self.done)
        self.wait_idle()
        stored = self.read_chat(self.first)
        self.assertEqual((stored["title"], stored["updated"]), ("First", "2020-01-01T00:00:00"))

    def test_empty_rename_is_ignored(self):
        self.bridge.openChat(self.first)
        self.settle(lambda: self.bridge.current.get("chatId") == self.first)
        self.bridge.rename("   ")
        self.wait_idle()
        self.assertEqual(self.read_chat(self.first)["title"], "First")

    def test_archive_and_unarchive(self):
        self.bridge.openChat(self.first)
        self.settle(lambda: self.bridge.current.get("chatId") == self.first)
        self.bridge.archive()
        self.settle(lambda: self.bridge.current.get("isArchived") is True)
        self.assertEqual([i["id"] for i in self.bridge.current["menuItems"]],
                         ["edit", "move", "unarchive", "delete"])
        self.settle(lambda: self.bridge.archivedCount == 1)
        self.assertEqual(self.bridge.model.rowCount(), 1)
        self.assertFalse(self.bridge.current["titleEditable"])
        self.bridge.unarchive()
        self.settle(lambda: self.bridge.current.get("isArchived") is False)
        self.settle(lambda: self.bridge.archivedCount == 0)

    def test_archived_section_state_is_remembered(self):
        self.assertFalse(self.bridge.archivedExpanded)
        self.bridge.archivedExpanded = True
        self.assertTrue(self.bridge.archivedExpanded)

    def test_side_menu_sections(self):
        self.assertEqual(self.bridge.section, "chats")
        self.bridge.openSection("archived")
        self.assertEqual(self.bridge.section, "archived")
        self.assertEqual(self.bridge.menuView, "list")
        self.bridge.showSections()
        self.assertEqual(self.bridge.section, "")
        self.bridge.openSection("bogus")
        self.assertEqual(self.bridge.section, "")
        self.bridge.openSection("chats")
        self.assertEqual(self.bridge.ui_state()["section"], "chats")

    def test_section_flags_are_kept_for_the_session(self):
        self.assertTrue(self.bridge.uiFlag("context.fragments", True))
        self.bridge.setUiFlag("context.fragments", False)
        self.assertFalse(self.bridge.uiFlag("context.fragments", True))

    def test_archive_asks_to_focus_the_moved_chat_then_its_neighbour(self):
        requested = []
        self.bridge.focusChatRequested.connect(requested.append)
        self.bridge.archiveChat(self.first)
        self.settle(lambda: self.bridge.archivedCount == 1 and requested)
        self.assertEqual(requested[0][0], self.first)

    def test_delete_opens_a_new_draft_and_notifies(self):
        self.bridge.openChat(self.first)
        self.settle(lambda: self.bridge.current.get("chatId") == self.first)
        text = self.bridge.deleteText()
        self.assertEqual(text["key"], "deleteDialog.text")
        self.assertEqual(text["params"]["name"], "First")
        self.bridge.deleteChat()
        self.settle(lambda: self.deleted == [self.first])
        self.assertEqual(self.app_state.openChatId, "")
        self.assertEqual(self.opened[-1], "")
        self.assertNotIn(self.first + ".json", self.chats_on_disk())
        self.settle(lambda: self.bridge.model.rowCount() == 1)

    def test_menu_items_follow_the_archived_state(self):
        self.assertEqual([i["id"] for i in self.bridge.menuItemsFor(False)],
                         ["edit", "move", "archive", "delete"])
        self.assertEqual([i["id"] for i in self.bridge.menuItemsFor(True)],
                         ["edit", "move", "unarchive", "delete"])

    def test_actions_on_another_chat_do_not_open_it(self):
        self.bridge.openChat(self.first)
        self.settle(lambda: self.bridge.current.get("chatId") == self.first)
        self.opened.clear()
        self.bridge.editChat(self.second, "Renamed second", "its goal")
        self.settle(lambda: "edit" in self.done)
        self.assertEqual(self.read_chat(self.second)["title"], "Renamed second")
        self.assertEqual(self.read_chat(self.second)["goal"], "its goal")
        self.bridge.archiveChat(self.second)
        self.settle(lambda: self.bridge.archivedCount == 1)
        self.assertEqual(self.read_chat(self.second)["status"], "archived")
        self.bridge.unarchiveChat(self.second)
        self.settle(lambda: self.bridge.archivedCount == 0)
        self.assertEqual(self.app_state.openChatId, self.first)
        self.assertEqual(self.bridge.current["chatId"], self.first)
        self.assertEqual(self.opened, [])

    def test_load_details_reports_title_and_goal(self):
        loaded = []
        self.bridge.detailsLoaded.connect(loaded.append)
        self.bridge.editChat(self.second, "Second", "the goal")
        self.settle(lambda: "edit" in self.done)
        self.bridge.loadDetails(self.second)
        self.settle(lambda: bool(loaded))
        self.assertEqual(loaded[0]["chatId"], self.second)
        self.assertEqual(loaded[0]["title"], "Second")
        self.assertEqual(loaded[0]["goal"], "the goal")
        self.assertEqual(self.app_state.openChatId, "")

    def test_deleting_another_chat_keeps_the_open_one(self):
        self.bridge.openChat(self.first)
        self.settle(lambda: self.bridge.current.get("chatId") == self.first)
        self.opened.clear()
        text = self.bridge.deleteTextFor("Second")
        self.assertEqual(text["params"]["name"], "Second")
        self.bridge.deleteChatById(self.second)
        self.settle(lambda: self.deleted == [self.second])
        self.assertNotIn(self.second + ".json", self.chats_on_disk())
        self.assertEqual(self.app_state.openChatId, self.first)
        self.assertEqual(self.opened, [])
        self.settle(lambda: self.bridge.model.rowCount() == 1)

    def test_resolve_new_reports_the_service_error(self):
        self.bridge.openChat(self.first)
        self.settle(lambda: self.bridge.current.get("chatId") == self.first)
        self.bridge.resolveNew("../bad", "Real")
        self.settle(lambda: bool(self.failures))
        action, error = self.failures[0]
        self.assertEqual(action, "resolveNew")
        self.assertEqual(error["code"], "invalid_name")

    def test_open_missing_chat_reports_the_load_error(self):
        self.bridge.openChat("20200101-000000-nope")
        self.settle(lambda: any(a == "load" for a, _ in self.failures))

    def test_chats_changed_event_refreshes_the_list(self):
        self.settle(lambda: self.bridge.model.rowCount() == 2)
        self.create_chat(title="Third")
        self.events.chatsChanged.emit()
        self.settle(lambda: self.bridge.model.rowCount() == 3)


class TestProjectsBridge(BridgeCase, ServiceHome):

    def setUp(self):
        super().setUp()
        self.loose = self.create_chat(title="Loose")["id"]
        self.make_bridge()
        self.settle(lambda: self.bridge.model.rowCount() == 1)

    def project(self, name="Bank 1"):
        self.bridge.createProject(name)
        self.settle(lambda: any(r["kind"] == "project" and r["name"] == name
                                for r in self.bridge.projectTree))
        return next(r for r in self.bridge.projectTree if r["name"] == name)["id"]

    def test_create_opens_the_new_project(self):
        pid = self.project()
        self.assertEqual(self.bridge.projectCount, 1)
        self.assertTrue(self.bridge.isExpanded(pid))
        self.assertIn("project", self.done)

    def test_move_shows_the_chat_in_the_tree_and_the_breadcrumb(self):
        pid = self.project()
        self.bridge.createSubproject(pid, "Login")
        self.settle(lambda: any(r["kind"] == "subproject" for r in self.bridge.projectTree))
        sid = next(r for r in self.bridge.projectTree if r["kind"] == "subproject")["id"]
        self.bridge.moveChat(self.loose, pid, sid)
        self.settle(lambda: any(r["kind"] == "chat" for r in self.bridge.projectTree))
        row = next(r for r in self.bridge.projectTree if r["kind"] == "chat")
        self.assertEqual((row["chatId"], row["depth"], row["place"]), (self.loose, 2, ""))
        self.settle(lambda: self.bridge.model.rows()[0]["place"] != "")
        self.assertEqual(self.bridge.model.rows()[0]["place"], "Bank 1 \u203a Login")
        self.assertEqual(self.bridge.placeOf(self.loose), {"projectId": pid, "subprojectId": sid})
        self.assertEqual(self.bridge.chatsToMove(pid, ""), 1)

    def test_delete_keeps_the_chats(self):
        pid = self.project()
        self.bridge.moveChat(self.loose, pid, "")
        self.settle(lambda: self.bridge.placeOf(self.loose)["projectId"] == pid)
        self.bridge.deleteProject(pid)
        self.settle(lambda: self.bridge.projectCount == 0)
        self.settle(lambda: self.bridge.placeOf(self.loose)["projectId"] == "")
        self.assertEqual(self.bridge.model.rowCount(), 1)

    def test_bad_name_is_reported(self):
        self.bridge.createProject("   ")
        self.settle(lambda: self.failures)
        self.assertEqual(self.failures[-1][0], "project")
        self.assertEqual(self.failures[-1][1]["code"], "project_name_invalid")

    def test_new_chat_in_a_project_sets_the_draft_place(self):
        pid = self.project()
        self.bridge.newChatIn(pid, "")
        self.assertEqual(self.app_state.draftPlace, {"projectId": pid, "subprojectId": ""})
        self.assertEqual(self.bridge.draftPlaceText, "Bank 1")
        self.bridge.newChat()
        self.assertEqual(self.app_state.draftPlace["projectId"], "")

    def test_expand_and_collapse(self):
        pid = self.project()
        self.bridge.setExpanded(pid, False)
        self.assertFalse(self.bridge.isExpanded(pid))
        self.assertEqual(self.bridge.ui_state()["flags"]["tree." + pid], False)


class TestBlocks(BridgeCase, FakeProviderService):

    def test_fragments_and_versions_of_a_sent_chat(self):
        self.make_bridge()
        chat_id = self.create_chat()["id"]
        self.call(self.service.send, chat_id, dict(GOLDEN_INPUT_DOC))
        self.bridge.openChat(chat_id)
        self.settle(lambda: len(self.bridge.current.get("blocks", [])) == 2)
        block = self.bridge.current["blocks"][0]
        self.assertTrue(block["name"].endswith(".kt"))
        loaded = []
        self.bridge.blockLoaded.connect(lambda block_id, view: loaded.append((block_id, view)))
        self.bridge.loadBlock(block["blockId"])
        self.settle(lambda: bool(loaded))
        self.assertEqual(loaded[0][0], block["blockId"])
        version = loaded[0][1]["versions"][-1]
        lines = self.bridge.blockLines(version, "code")
        self.assertEqual(lines[0]["kind"], "")
        self.assertIn("class", lines[0]["text"])
        self.assertEqual(self.bridge.blockViewText(version, "sent"), version["sent"])
        failed = []
        self.bridge.blockFailed.connect(lambda block_id, error: failed.append((block_id, error)))
        self.bridge.loadBlock("missing")
        self.settle(lambda: bool(failed))
        self.assertEqual(failed[0][0], "missing")
        self.assertEqual(failed[0][1]["code"], "block_not_found")

    def test_load_block_without_an_open_chat_fails_instead_of_staying_silent(self):
        self.make_bridge()
        self.assertEqual(self.app_state.openChatId, "")
        failed = []
        self.bridge.blockFailed.connect(lambda block_id, error: failed.append((block_id, error)))
        self.bridge.loadBlock("b1")
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0][0], "b1")
        self.assertEqual(failed[0][1]["code"], "chat_not_found")

    def test_changes_view_marks_added_and_skipped_lines(self):
        self.make_bridge()
        version = {"n": 2, "code": "x", "sent": "y", "changes": [
            {"type": "same", "text": "a"}, {"type": "added", "text": "b"},
            {"type": "removed", "text": "c"}, {"type": "skip", "text": "12 unchanged lines"}]}
        lines = self.bridge.blockLines(version, "changes")
        self.assertEqual([line["kind"] for line in lines], ["", "added", "removed", "skip"])
        self.assertEqual(lines[1]["text"], "+ b")
        self.assertEqual(lines[3]["count"], 12)
        self.assertEqual(self.bridge.blockLines({"n": 1, "code": "x", "changes": None}, "changes")[0]["text"], "x")


class TestBlockDialogQml(FakeProviderService):
    """The fragment dialog of the side menu, on the real QML."""

    @classmethod
    def setUpClass(cls):
        gui_app()

    def _open_dialog(self, block_id=None):
        from PySide6.QtCore import Q_ARG, QMetaObject

        from codeveil.desktop.app import DesktopShell

        chat_id = self.create_chat()["id"]
        self.call(self.service.send, chat_id, dict(GOLDEN_INPUT_DOC))
        shell = DesktopShell("en", service=self.service)
        self.assertTrue(shell.load())
        self.addCleanup(shell.close)
        chats = shell.bridges["chats"]
        chats.openChat(chat_id)
        self.assertTrue(spin_until(lambda: len(chats.current.get("blocks", [])) == 2))
        block = chats.current["blocks"][0]
        # Keep the window wrapper alive: a dropped temporary takes the QML tree with it.
        self.window = shell.window
        dialog = self.window.findChild(QObject, "contextBlockDialog")
        self.assertIsNotNone(dialog)
        QMetaObject.invokeMethod(dialog, "show", Q_ARG("QVariant", block_id or block["blockId"]),
                                 Q_ARG("QVariant", block["name"]))
        return shell, dialog

    def test_a_sent_file_row_finds_its_block(self):
        # The Review tab's last send lists files; a row opens its block.
        shell, _dialog = self._open_dialog()
        chats = shell.bridges["chats"]
        raw = chats._view["blocks"][0]
        found = chats.blockFor(raw["filename_real"], raw.get("label") or "")
        self.assertEqual(found["blockId"], raw["block_id"])
        self.assertEqual(chats.blockFor("Missing.kt", ""), {})

    def test_review_tab_file_row_opens_how_it_was_sent(self):
        # Review tab, last send: files are rows; a click opens the file's
        # window on How it was sent.
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtTest import QTest
        shell, dialog = self._open_dialog()
        dialog.setProperty("visible", False)
        self.assertTrue(spin_until(lambda: not dialog.property("opened"), 3000))
        shell.app_state.setPanelOpen(True)
        shell.app_state.setContextTab("review")
        review = shell.bridges["review"]
        self.assertTrue(spin_until(lambda: len(review.lastSegments) > 0, 5000))
        key = next(s["key"] for s in review.lastSegments if s["key"].startswith("file:"))
        row = None

        def find_row():
            nonlocal row
            stack = [self.window.contentItem()]
            while stack:
                item = stack.pop()
                if item.objectName() == "fileRow_" + key and item.isVisible():
                    row = item
                    return True
                stack.extend(item.childItems())
            return False
        self.assertTrue(spin_until(find_row, 3000))

        def center():
            return row.mapToScene(QPointF(row.width() / 2, row.height() / 2)).toPoint()
        # The panel slides in: click once it is in place.
        self.assertTrue(spin_until(lambda: center().x() < row.window().width(), 3000))
        spin_until(lambda: False, 400)
        QTest.mouseClick(row.window(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         center())
        self.assertTrue(spin_until(lambda: dialog.property("opened"), 3000))
        self.assertEqual(dialog.property("view"), "sent")

    def test_dialog_shows_the_versions_of_the_fragment(self):
        _shell, dialog = self._open_dialog()
        self.assertTrue(spin_until(lambda: not dialog.property("loading"), 3000),
                        "the fragment dialog stays on loading")
        self.assertIsNone(dialog.property("error"))
        self.assertIsNotNone(dialog.property("current"))

    def test_switching_views_keeps_the_note_height(self):
        # The note under the view switch ("how it was sent" adds a line)
        # keeps one height, so the code below does not jump.
        from PySide6.QtWidgets import QApplication
        _shell, dialog = self._open_dialog()
        self.assertTrue(spin_until(lambda: not dialog.property("loading"), 3000))
        stack, note = [dialog.property("contentItem")], None
        while stack and note is None:
            item = stack.pop()
            note = item if item.objectName() == "blockNote" else None
            stack.extend(item.childItems())
        self.assertIsNotNone(note)
        heights = []
        for view in ("code", "sent", "code"):
            dialog.setProperty("view", view)
            for _ in range(5):
                QApplication.processEvents()
            heights.append(note.property("implicitHeight"))
        self.assertEqual(len(set(heights)), 1, heights)
        self.assertGreater(heights[0], 0)

    def test_changes_view_only_with_a_previous_version(self):
        # A first version has nothing to compare with: no Changes button;
        # the views are Code and How it was sent, Changes would go last.
        _shell, dialog = self._open_dialog()
        self.assertTrue(spin_until(lambda: not dialog.property("loading"), 3000))
        stack, views = [dialog.property("contentItem")], None
        while stack and views is None:
            item = stack.pop()
            views = item if item.objectName() == "blockViews" else None
            stack.extend(item.childItems())
        self.assertIsNotNone(views)
        options = views.property("options").toVariant()
        self.assertEqual([option["value"] for option in options], ["code", "sent"])

    def test_the_window_can_be_resized_and_maximized(self):
        # Owner: the file window can be made bigger (edges, maximize) and
        # keeps that size for the next file.
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        _shell, dialog = self._open_dialog()
        self.assertTrue(spin_until(lambda: not dialog.property("loading"), 3000))
        self.assertTrue(spin_until(lambda: dialog.property("opened"), 3000))
        background = dialog.property("background")
        stack, grip = [background], None
        while stack and grip is None:
            item = stack.pop()
            grip = item if item.objectName() == "gripRight" else None
            stack.extend(item.childItems())
        self.assertIsNotNone(grip)
        before = dialog.property("width")
        quick = grip.window()
        center = grip.mapToScene(QPointF(grip.width() / 2, grip.height() / 2)).toPoint()
        QTest.mousePress(quick, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center)
        for step in range(1, 6):
            QTest.mouseMove(quick, center - QPoint(10 * step, 0))
            QApplication.processEvents()
        QTest.mouseRelease(quick, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                           center - QPoint(50, 0))
        QApplication.processEvents()
        self.assertLess(dialog.property("width"), before)
        stack, button = [dialog.property("contentItem")], None
        while stack and button is None:
            item = stack.pop()
            button = item if item.objectName() == "fileWindowMaximize" else None
            stack.extend(item.childItems())
        self.assertIsNotNone(button)
        QTest.mouseClick(quick, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         button.mapToScene(QPointF(button.width() / 2, button.height() / 2)).toPoint())
        QApplication.processEvents()
        self.assertEqual(dialog.property("width"), dialog.property("parent").property("width") - 48)

    def test_dialog_shows_an_error_when_the_fragment_cannot_be_loaded(self):
        _shell, dialog = self._open_dialog(block_id="missing")
        self.assertTrue(spin_until(lambda: not dialog.property("loading"), 3000),
                        "the fragment dialog stays on loading")
        self.assertIsNotNone(dialog.property("error"))

    def test_dialog_shows_an_error_without_an_open_chat(self):
        shell, dialog = self._open_dialog()
        spin_until(lambda: not dialog.property("loading"), 3000)
        chats = shell.bridges["chats"]
        chats.newChat()
        self.assertTrue(spin_until(lambda: chats.current.get("isDraft"), 3000))
        from PySide6.QtCore import Q_ARG, QMetaObject
        QMetaObject.invokeMethod(dialog, "show", Q_ARG("QVariant", "any"), Q_ARG("QVariant", "A.kt"))
        self.assertTrue(spin_until(lambda: not dialog.property("loading"), 3000),
                        "the fragment dialog stays on loading")
        self.assertIsNotNone(dialog.property("error"))


class TestQml(ServiceHome):

    @classmethod
    def setUpClass(cls):
        gui_app()

    def _run(self, language):
        from PySide6.QtCore import qInstallMessageHandler

        from codeveil.desktop.app import DesktopShell

        first = self.create_chat(title="First")["id"]
        second = self.create_chat(title="Second")["id"]
        self.call(self.service.archive, second)
        messages = []
        previous = qInstallMessageHandler(lambda mode, context, text: messages.append(text))
        try:
            shell = DesktopShell(language, service=self.service)
            self.assertTrue(shell.load())
            chats = shell.bridges["chats"]
            spin_until(lambda: chats.model.rowCount() == 1 and chats.archivedCount == 1)
            chats.archivedExpanded = True
            spin_until(lambda: False, 200)
            chats.openChat(first)
            spin_until(lambda: chats.current.get("chatId") == first)
            spin_until(lambda: False, 300)
            root = shell.window
            texts = [item.property("text") for item in root.findChildren(QObject)
                     if item.property("text") is not None]
            chats.showList()
            spin_until(lambda: False, 100)
            chats.newChat()
            spin_until(lambda: False, 200)
            # Projects: the tree, a draft placed in a project and the dialogs.
            chats.createProject("Bank 1")
            spin_until(lambda: chats.projectCount == 1)
            pid = chats.projectTree[0]["id"]
            chats.createSubproject(pid, "Login")
            spin_until(lambda: len(chats.projectTree) > 1)
            chats.setUiFlag("menu.projectsOpen", True)
            chats.newChatIn(pid, "")
            spin_until(lambda: False, 200)
            chats.requestMove(first)
            spin_until(lambda: False, 200)
            chats.requestProjectDialog("deleteProject", pid, "")
            spin_until(lambda: False, 200)
            shell.app_state.togglePanel()
            shell.close()
        finally:
            qInstallMessageHandler(previous)
        messages = [m for m in messages if not m.startswith("QFontDatabase")]
        return shell.warnings, messages, texts

    def test_qml_loads_without_warnings_in_both_languages(self):
        for language in ("en", "es"):
            warnings, messages, texts = self._run(language)
            self.assertEqual(warnings, [], language)
            self.assertEqual(messages, [], language)
            self.assertIn("First", texts)
            self.tasks_done()

    def tasks_done(self):
        spin_until(lambda: False, 50)


if __name__ == "__main__":
    unittest.main()
