"""Projects and subprojects: the projects.json store, chats placed in them,
moves, deletes that never touch a chat, maintenance that keeps the
archived chats of a project, and project names never reaching the AI.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from service_base import FakeProviderService, ServiceHome  # noqa: E402
from test_api import INPUT_DOC  # noqa: E402

from codeveil.chat.chats import TIME_FORMAT, Turn  # noqa: E402
from codeveil.chat.projects import NAME_MAX, ProjectError, ProjectStore  # noqa: E402
from codeveil.errors import ErrorCode  # noqa: E402
from codeveil import migrations  # noqa: E402


class TestProjectStore(ServiceHome):
    def setUp(self):
        super().setUp()
        self.store = ProjectStore(self.home)

    def test_missing_file_is_empty(self):
        self.assertEqual(self.store.list(), [])
        self.assertFalse(os.path.exists(os.path.join(self.home, "projects.json")))

    def test_create_rename_delete(self):
        bank = self.store.create_project("  Bank   One ")
        self.assertEqual(bank["name"], "Bank One")
        self.assertTrue(bank["id"].startswith("p_"))
        login = self.store.create_subproject(bank["id"], "Login")
        self.assertTrue(login["id"].startswith("s_"))
        self.store.rename_project(bank["id"], "Bank 1")
        self.store.rename_subproject(login["id"], "Login flow")
        [project] = self.store.list()
        self.assertEqual(project["name"], "Bank 1")
        self.assertEqual([s["name"] for s in project["subprojects"]], ["Login flow"])
        self.assertEqual(self.store.delete_subproject(login["id"]), bank["id"])
        self.store.delete_project(bank["id"])
        self.assertEqual(self.store.list(), [])

    def test_file_format(self):
        bank = self.store.create_project("Bank 1")
        self.store.create_subproject(bank["id"], "Login")
        with open(os.path.join(self.home, "projects.json"), encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(data["version"], migrations.PROJECTS.current)
        project = data["projects"][0]
        self.assertEqual(project["settings"], {})
        self.assertEqual(project["subprojects"][0]["settings"], {})

    def test_settings_are_kept_on_changes(self):
        bank = self.store.create_project("Bank 1")
        path = os.path.join(self.home, "projects.json")
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["projects"][0]["settings"] = {"packs_off": ["retrofit"]}
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        self.store.rename_project(bank["id"], "Bank 2")
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(data["projects"][0]["settings"], {"packs_off": ["retrofit"]})

    def test_names_unique_per_level_ignoring_case(self):
        bank = self.store.create_project("Bank 1")
        other = self.store.create_project("Other")
        with self.assertRaises(ProjectError) as caught:
            self.store.create_project("bank 1")
        self.assertEqual(caught.exception.code, ErrorCode.PROJECT_NAME_TAKEN)
        with self.assertRaises(ProjectError):
            self.store.rename_project(other["id"], "BANK 1")
        self.store.rename_project(bank["id"], "BANK 1")
        self.store.create_subproject(bank["id"], "Login")
        self.store.create_subproject(other["id"], "Login")
        with self.assertRaises(ProjectError):
            self.store.create_subproject(bank["id"], "login")

    def test_invalid_names(self):
        for name in ("", "   ", None, "x" * (NAME_MAX + 1)):
            with self.subTest(name=name):
                with self.assertRaises(ProjectError) as caught:
                    self.store.create_project(name)
                self.assertEqual(caught.exception.code, ErrorCode.PROJECT_NAME_INVALID)
        self.assertEqual(self.store.create_project("a\nb")["name"], "a b")

    def test_unknown_ids(self):
        with self.assertRaises(ProjectError) as caught:
            self.store.rename_project("p_missing", "x")
        self.assertEqual(caught.exception.code, ErrorCode.PROJECT_NOT_FOUND)
        self.assertEqual(caught.exception.status, 404)
        with self.assertRaises(ProjectError) as caught:
            self.store.delete_subproject("s_missing")
        self.assertEqual(caught.exception.code, ErrorCode.SUBPROJECT_NOT_FOUND)

    def test_broken_file_is_never_overwritten(self):
        path = os.path.join(self.home, "projects.json")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{broken")
        with self.assertRaises(ProjectError) as caught:
            self.store.create_project("Bank 1")
        self.assertEqual(caught.exception.code, ErrorCode.PROJECTS_CORRUPT)
        with open(path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "{broken")

    def test_broken_entries_are_skipped(self):
        path = os.path.join(self.home, "projects.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"version": 1, "projects": [
                {"id": "p_ok", "name": "Ok", "subprojects": [{"id": "x", "name": "bad"},
                                                            {"id": "s_ok", "name": "Sub"}]},
                {"id": "p_noname"}, "junk", {"id": "p_ok", "name": "Duplicate"},
            ]}, handle)
        [project] = self.store.list()
        self.assertEqual(project["id"], "p_ok")
        self.assertEqual([s["id"] for s in project["subprojects"]], ["s_ok"])

    def test_newer_file_is_refused(self):
        path = os.path.join(self.home, "projects.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"version": migrations.PROJECTS.current + 1, "projects": []}, handle)
        with self.assertRaises(ProjectError):
            self.store.list()

    def test_concurrent_changes_lose_nothing(self):
        stores = [ProjectStore(self.home) for _ in range(4)]

        def work(index):
            for n in range(10):
                stores[index].create_project("P%d-%d" % (index, n))

        threads = [threading.Thread(target=work, args=(i,)) for i in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(self.store.list()), 40)

    def test_resolve(self):
        bank = self.store.create_project("Bank 1")
        login = self.store.create_subproject(bank["id"], "Login")
        other = self.store.create_project("Other")
        resolve = self.store.resolve
        self.assertEqual(resolve(bank["id"], login["id"]), (bank["id"], login["id"]))
        self.assertEqual(resolve(bank["id"], None), (bank["id"], None))
        self.assertEqual(resolve("p_gone", login["id"]), (None, None))
        self.assertEqual(resolve(None, login["id"]), (None, None))
        # A subproject of another project is not a place of this one.
        self.assertEqual(resolve(other["id"], login["id"]), (other["id"], None))


class TestServiceProjects(ServiceHome):
    def make(self, **place):
        data = {"title": "t", "goal": "g", "terms": []}
        data.update(place)
        return self.call(self.service.create_chat, data)

    def listed(self, chat_id):
        return next(i for i in self.call(self.service.list_chats) if i["id"] == chat_id)

    def test_old_chats_have_no_project(self):
        chat = self.make()
        self.assertIsNone(chat["project_id"])
        self.assertNotIn("project_id", self.read_chat(chat["id"]))
        self.assertIsNone(self.listed(chat["id"])["project_id"])

    def test_create_chat_in_place(self):
        bank = self.call(self.service.create_project, {"name": "Bank 1"})
        login = self.call(self.service.create_subproject, bank["id"], {"name": "Login"})
        chat = self.make(project_id=bank["id"], subproject_id=login["id"])
        self.assertEqual((chat["project_id"], chat["subproject_id"]), (bank["id"], login["id"]))
        stored = self.read_chat(chat["id"])
        self.assertEqual((stored["project_id"], stored["subproject_id"]), (bank["id"], login["id"]))
        self.assertEqual(self.listed(chat["id"])["subproject_id"], login["id"])

    def test_list_projects_view(self):
        bank = self.call(self.service.create_project, {"name": "Bank 1"})
        self.call(self.service.create_subproject, bank["id"], {"name": "Login"})
        [view] = self.call(self.service.list_projects)
        self.assertEqual(sorted(view), ["created", "id", "name", "subprojects", "updated"])
        self.assertEqual(view["subprojects"][0]["name"], "Login")
        renamed = self.call(self.service.rename_project, bank["id"], {"name": "Bank 2"})
        self.assertEqual(renamed["name"], "Bank 2")

    def test_move_chat(self):
        bank = self.call(self.service.create_project, {"name": "Bank 1"})
        login = self.call(self.service.create_subproject, bank["id"], {"name": "Login"})
        chat = self.make()
        before = self.read_chat(chat["id"])["updated"]
        place = self.call(self.service.move_chat, chat["id"],
                          {"project_id": bank["id"], "subproject_id": login["id"]})
        self.assertEqual(place, {"ok": True, "project_id": bank["id"], "subproject_id": login["id"]})
        stored = self.read_chat(chat["id"])
        self.assertEqual(stored["subproject_id"], login["id"])
        self.assertEqual(stored["updated"], before)
        self.call(self.service.move_chat, chat["id"], {"project_id": None})
        self.assertNotIn("project_id", self.read_chat(chat["id"]))

    def test_move_archived_chat(self):
        bank = self.call(self.service.create_project, {"name": "Bank 1"})
        chat = self.make()
        self.call(self.service.archive, chat["id"])
        self.call(self.service.move_chat, chat["id"], {"project_id": bank["id"]})
        self.assertEqual(self.listed(chat["id"])["project_id"], bank["id"])

    def test_move_to_unknown_place(self):
        bank = self.call(self.service.create_project, {"name": "Bank 1"})
        other = self.call(self.service.create_project, {"name": "Other"})
        foreign = self.call(self.service.create_subproject, other["id"], {"name": "Sub"})
        chat = self.make()
        result = self.call(self.service.move_chat, chat["id"], {"project_id": "p_gone"},
                           expected=404)
        self.assertEqual(result["error"]["code"], ErrorCode.PROJECT_NOT_FOUND)
        result = self.call(self.service.move_chat, chat["id"],
                           {"project_id": bank["id"], "subproject_id": foreign["id"]},
                           expected=404)
        self.assertEqual(result["error"]["code"], ErrorCode.SUBPROJECT_NOT_FOUND)

    def test_move_waits_for_a_send(self):
        bank = self.call(self.service.create_project, {"name": "Bank 1"})
        chat = self.make()
        self.service.busy_timeout = 0.05
        with self.service.lock(chat["id"]):
            result = self.call(self.service.move_chat, chat["id"],
                               {"project_id": bank["id"]}, expected=409)
        self.assertEqual(result["error"]["code"], ErrorCode.CHAT_BUSY)

    def test_deletes_never_delete_chats(self):
        bank = self.call(self.service.create_project, {"name": "Bank 1"})
        login = self.call(self.service.create_subproject, bank["id"], {"name": "Login"})
        in_sub = self.make(project_id=bank["id"], subproject_id=login["id"])
        in_project = self.make(project_id=bank["id"])
        self.call(self.service.delete_subproject, login["id"])
        self.assertEqual(self.listed(in_sub["id"])["project_id"], bank["id"])
        self.assertIsNone(self.listed(in_sub["id"])["subproject_id"])
        self.call(self.service.delete_project, bank["id"])
        for chat in (in_sub, in_project):
            item = self.listed(chat["id"])
            self.assertEqual((item["project_id"], item["subproject_id"]), (None, None))
            self.assertIsNone(self.call(self.service.load_chat, chat["id"])["project_id"])
        self.assertEqual(len(self.chats_on_disk()), 2)

    def test_draft_and_fork_keep_the_place(self):
        bank = self.call(self.service.create_project, {"name": "Bank 1"})
        draft = self.service._draft_chat({"project_id": bank["id"], "subproject_id": "s_gone"})
        self.assertEqual((draft.project_id, draft.subproject_id), (bank["id"], None))
        source = self.make(project_id=bank["id"])
        stored = self.service.store.load(source["id"])
        stored.turns.append(Turn(n=1, role="message", text="hi", at="", meta={}))
        self.service.store.save(stored)
        fork = self.service._draft_chat({"fork": {"chat_id": source["id"], "before": 1}})
        self.assertEqual(fork.project_id, bank["id"])

    def test_maintenance_keeps_archived_chats_of_projects(self):
        bank = self.call(self.service.create_project, {"name": "Bank 1"})
        kept = self.make(project_id=bank["id"])
        loose = self.make()
        old = (datetime.now(timezone.utc) - timedelta(days=400)).strftime(TIME_FORMAT)
        for chat_id in (kept["id"], loose["id"]):
            chat = self.service.store.load(chat_id)
            chat.archive(old)
            self.service.store.save(chat, touch=False)
        result = self.service.maintain(force=True)
        self.assertEqual(result["deleted"], [loose["id"]])
        self.assertEqual(self.chats_on_disk(), [kept["id"] + ".json"])
        # Once its project is gone, it is a chat like any other.
        self.call(self.service.delete_project, bank["id"])
        result = self.service.maintain(force=True)
        self.assertEqual(result["deleted"], [kept["id"]])

    def test_old_chats_still_archive_in_projects(self):
        bank = self.call(self.service.create_project, {"name": "Bank 1"})
        chat = self.make(project_id=bank["id"])
        stored = self.service.store.load(chat["id"])
        stored.updated = (datetime.now(timezone.utc) - timedelta(days=60)).strftime(TIME_FORMAT)
        self.service.store.save(stored, touch=False)
        result = self.service.maintain(force=True)
        self.assertEqual(result["archived"], [chat["id"]])


class TestProjectNamesStayLocal(FakeProviderService):
    def test_names_never_reach_the_provider(self):
        bank = self.call(self.service.create_project, {"name": "SecretBankName"})
        login = self.call(self.service.create_subproject, bank["id"], {"name": "SecretFeature"})
        chat = self.call(self.service.create_chat, {"title": "t", "goal": "g", "terms": [],
                                                   "project_id": bank["id"],
                                                   "subproject_id": login["id"]})
        sent = self.call(self.service.send, chat["id"], INPUT_DOC)
        self.assertTrue(sent["ok"], sent)
        for request in self.fake.received:
            self.assertNotIn("SecretBankName", request["raw"])
            self.assertNotIn("SecretFeature", request["raw"])
            self.assertNotIn(bank["id"], request["raw"])
