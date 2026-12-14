"""Library packs turned on and off by hand per chat (chat/packs.py, the
Libraries panel) and the read-only catalog of every pack.

Privacy rule: turning a pack off obfuscates its names again, even when an
import turns it on; a user class that shares a library name (Call) is then
obfuscated. Turning one on by hand keeps its names without an import.
"""

from __future__ import annotations

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import BaseApi  # noqa: E402
from test_pack_activation import LATER_SNIPPET, RETROFIT_API, USER_CALL, sent_text  # noqa: E402
from test_service import BaseService  # noqa: E402

from codeveil import libraries  # noqa: E402
from codeveil.chat import packs  # noqa: E402
from codeveil.chat.api import preview_turn_api  # noqa: E402
from codeveil.chat.rewind import fork_copy  # noqa: E402
from codeveil.chat.turns import Fragment  # noqa: E402
from codeveil.errors import ErrorCode  # noqa: E402

USER_CALL_WITH_RETROFIT = (
    "package com.shop.phone\n\n"
    "import retrofit2.http.GET\n\n"
    "class Call(val number: String) {\n"
    "    fun dial(): Boolean = number.isNotEmpty()\n"
    "}\n"
)


def doc(filename, code, **extra):
    data = {"message": "check", "provider": "fake", "model": "model-one",
            "fragments": [{"filename": filename, "label": "", "code": code, "mode": "auto"}]}
    data.update(extra)
    return data


def preview_text(preview) -> str:
    return "\n".join(message["content"] for message in preview["messages"])


class TestRules(unittest.TestCase):
    def test_active_packs(self):
        self.assertEqual(packs.active_packs({"retrofit", "room"}, {"gson"}, {"room"}),
                         frozenset({"retrofit", "gson"}))
        self.assertEqual(packs.active_packs((), (), ()), frozenset())

    def test_set_pack(self):
        on, off = packs.set_pack([], [], "retrofit", False)
        self.assertEqual((on, off), ([], ["retrofit"]))
        on, off = packs.set_pack(on, off, "retrofit", True)
        self.assertEqual((on, off), (["retrofit"], []))

    def test_known_ids_drop_the_rest(self):
        self.assertEqual(packs.known_ids(["room", "nope", 3, "room", "retrofit"]),
                         ["retrofit", "room"])
        self.assertEqual(packs.known_ids("retrofit"), [])

    def test_declared_names_skip_imports(self):
        found = packs.declared_names([Fragment("Call.kt", USER_CALL_WITH_RETROFIT)])
        self.assertIn("Call", found)
        self.assertIn("dial", found)
        self.assertNotIn("GET", found)
        self.assertEqual(packs.declared_names([Fragment("notes.txt", "class Call")]), set())

    def test_conflicts(self):
        found = packs.conflicts({"Call", "dial", "Database"})
        self.assertEqual(found["retrofit"], ["Call"])
        self.assertEqual(found["room"], ["Database"])
        self.assertNotIn("gson", found)

    def test_rows_states_and_order(self):
        rows = packs.rows(detected={"retrofit", "room"}, packs_on={"gson"}, packs_off={"room"},
                          pending={"okhttp"}, declared={"Call"})
        by_id = {row["id"]: row for row in rows}
        self.assertEqual(len(rows), len(libraries.builtin_packs()))
        self.assertEqual(by_id["retrofit"]["state"], packs.STATE_IMPORTED)
        self.assertEqual(by_id["okhttp"]["state"], packs.STATE_PENDING)
        self.assertEqual(by_id["gson"]["state"], packs.STATE_MANUAL)
        self.assertEqual(by_id["room"]["state"], packs.STATE_OFF)
        self.assertTrue(by_id["room"]["imported"])
        self.assertFalse(by_id["room"]["active"])
        self.assertEqual(by_id["timber"]["state"], packs.STATE_AVAILABLE)
        self.assertEqual(by_id["retrofit"]["conflicts"], ["Call"])
        self.assertEqual(by_id["okhttp"]["conflicts"], ["Call"])
        self.assertEqual([row["id"] for row in rows[:3]], ["retrofit", "okhttp", "gson"])
        self.assertEqual(rows[3]["id"], "room")
        self.assertEqual(by_id["retrofit"]["verified"], list(
            next(p for p in libraries.builtin_packs() if p.id == "retrofit").verified))

    def test_catalog_lists_every_pack(self):
        catalog = packs.catalog()
        self.assertEqual(len(catalog), len(libraries.builtin_packs()))
        retrofit = next(row for row in catalog if row["id"] == "retrofit")
        self.assertEqual(retrofit["triggers"], ["retrofit2."])
        swiftdata = next(row for row in catalog if row["id"] == "swiftdata")
        self.assertEqual(swiftdata["triggers"], ["import SwiftData"])
        self.assertEqual([row["ecosystem"] for row in catalog],
                         sorted(row["ecosystem"] for row in catalog))


class TestPanelLayout(unittest.TestCase):
    def test_a_row_stays_in_place_until_the_layout_is_rebuilt(self):
        from codeveil.ui_logic import libraries as rules

        chat = {"library_packs": ["retrofit"], "packs_on": [], "packs_off": [],
                "blocks": [{"filename_real": "Api.kt"}]}
        layout = rules.groups(rules.panel_rows(chat))
        before = [row["id"] for row in rules.place(rules.panel_rows(chat), layout)]
        chat["packs_on"], chat["packs_off"] = rules.choose(chat, "timber", True)
        chat["packs_on"], chat["packs_off"] = rules.choose(chat, "retrofit", False)
        placed = rules.place(rules.panel_rows(chat), layout)
        self.assertEqual([row["id"] for row in placed], before)
        by_id = {row["id"]: row for row in placed}
        self.assertEqual((by_id["timber"]["group"], by_id["timber"]["state"]), ("other", "manual"))
        self.assertEqual((by_id["retrofit"]["group"], by_id["retrofit"]["state"]), ("main", "off"))
        # Built again (a send, another chat): timber moves up with the active ones.
        rebuilt = rules.place(rules.panel_rows(chat), rules.groups(rules.panel_rows(chat)))
        self.assertEqual({row["id"]: row["group"] for row in rebuilt}["timber"], "main")


class TestLanguageMap(unittest.TestCase):
    def setUp(self):
        from codeveil import libraries
        self.packs = {pack.id: pack for pack in libraries.builtin_packs()}

    def test_ecosystems_come_from_the_languages(self):
        by_ecosystem = packs.ecosystem_languages()
        self.assertEqual(by_ecosystem["swift"], ["swift"])
        self.assertTrue({"java", "kotlin"} <= set(by_ecosystem["jvm"]))

    def test_a_jvm_library_goes_with_java_and_kotlin(self):
        self.assertEqual(packs.languages_of(self.packs["gson"]), ["java", "kotlin"])

    def test_languages_header_narrows_or_widens(self):
        self.assertEqual(packs.languages_of(self.packs["coil"]), ["kotlin"])
        self.assertIn("xml", packs.languages_of(self.packs["appcompat"]))

    def test_every_pack_has_a_language(self):
        for pack in self.packs.values():
            self.assertTrue(packs.languages_of(pack), pack.id)

    def test_panel_offers_only_the_libraries_of_the_chat_languages(self):
        from codeveil.ui_logic import libraries as rules

        def other(chat, langs=()):
            layout = rules.groups(rules.panel_rows(chat, pending_langs=langs))
            return {pid for pid, (group, _pos) in layout.items() if group == "other"}

        empty = {"library_packs": [], "packs_on": [], "packs_off": []}
        self.assertEqual(other(empty), set())
        java = other(empty, {"java"})
        self.assertIn("gson", java)
        self.assertNotIn("coil", java)
        self.assertNotIn("xctest", java)
        self.assertIn("coil", other(empty, {"kotlin"}))
        swift = other({**empty, "blocks": [{"filename_real": "View.swift"}]})
        self.assertIn("xctest", swift)
        self.assertNotIn("gson", swift)
        # A library turned on by hand stays in view whatever the files.
        kept = rules.groups(rules.panel_rows({**empty, "packs_on": ["gson"]}, pending_langs={"swift"}))
        self.assertEqual(kept["gson"][0], "main")


class TestManualThenImported(unittest.TestCase):
    def test_a_library_turned_on_by_hand_shows_its_import_once_it_comes(self):
        def state(**kw):
            return {row["id"]: row["state"] for row in packs.rows(**kw)}["gson"]

        self.assertEqual(state(packs_on=["gson"]), packs.STATE_MANUAL)
        # A file to send imports it: on with the next send because of it.
        self.assertEqual(state(packs_on=["gson"], pending=["gson"]), packs.STATE_PENDING)
        # Sent: the chat imports it.
        self.assertEqual(state(detected=["gson"], packs_on=["gson"]), packs.STATE_IMPORTED)


class TestChatPacksByHand(BaseApi):
    def test_off_wins_over_the_import(self):
        self.chat.packs_off = ["retrofit"]
        preview = preview_turn_api(self.chat, "check", [Fragment("Call.kt", USER_CALL_WITH_RETROFIT)])
        self.assertTrue(preview.ok, preview.error)
        self.assertNotIn("class Call", sent_text(preview))

    def test_import_alone_keeps_the_user_class(self):
        # The case the panel exists for: the import turns Retrofit on and
        # the user's own Call stays readable.
        preview = preview_turn_api(self.chat, "check", [Fragment("Call.kt", USER_CALL_WITH_RETROFIT)])
        self.assertTrue(preview.ok, preview.error)
        self.assertIn("class Call", sent_text(preview))

    def test_on_by_hand_keeps_names_without_an_import(self):
        self.chat.packs_on = ["retrofit"]
        preview = preview_turn_api(self.chat, "check", [Fragment("BookLoader.kt", LATER_SNIPPET)])
        self.assertTrue(preview.ok, preview.error)
        self.assertIn("Call<", sent_text(preview))

    def test_saved_and_read_back(self):
        self.chat.packs_on = ["gson"]
        self.chat.packs_off = ["retrofit"]
        self.store.save(self.chat)
        data = json.loads(self.chat_json())
        self.assertEqual((data["packs_on"], data["packs_off"]), (["gson"], ["retrofit"]))
        reloaded = self.store.load(self.chat.id)
        self.assertEqual((reloaded.packs_on, reloaded.packs_off), (["gson"], ["retrofit"]))

    def test_new_chat_writes_no_lists(self):
        data = json.loads(self.chat_json())
        self.assertNotIn("packs_on", data)
        self.assertNotIn("packs_off", data)

    def test_fork_keeps_the_draft_choices(self):
        fake = self.provider()
        self.assertTrue(self.send(fake, fragments=[Fragment("BookApi.kt", RETROFIT_API)]).ok)
        self.chat.packs_on = ["gson"]
        fresh = self.store.create("fork", "", [])
        fresh.packs_off = ["gson"]
        fork_copy(self.chat, 1, fresh)
        self.assertEqual(fresh.packs_off, ["gson"])
        self.assertEqual(fresh.packs_on, [])


class TestServiceLibraries(BaseService):
    def test_set_libraries(self):
        chat = self.chat()
        result = self.service.set_libraries(
            chat["id"], {"packs_on": ["gson", "nope", "room"], "packs_off": ["room"]})
        self.assertEqual(result, {"ok": True, "packs_on": ["gson"], "packs_off": ["room"]})
        view = self.service.load_chat(chat["id"])
        self.assertEqual((view["packs_on"], view["packs_off"]), (["gson"], ["room"]))

    def test_archived_chat_is_read_only(self):
        chat = self.chat()
        self.service.archive(chat["id"])
        self.assertAppError(ErrorCode.CHAT_ARCHIVED, 400, self.service.set_libraries,
                            chat["id"], {"packs_off": ["retrofit"]})

    def test_draft_choices_count_from_the_first_send(self):
        preview = self.service.draft_preview(
            doc("Call.kt", USER_CALL_WITH_RETROFIT, packs_off=["retrofit"]))
        self.assertTrue(preview["ok"], preview)
        self.assertNotIn("class Call", preview_text(preview))
        result = self.service.draft_send(doc("Call.kt", USER_CALL_WITH_RETROFIT, packs_off=["retrofit"]))
        self.assertTrue(result["ok"], result)
        view = self.service.load_chat(result["chat_id"])
        self.assertEqual(view["packs_off"], ["retrofit"])
        self.assertEqual(view["library_packs"], ["retrofit"])

    def test_view_reports_conflicts(self):
        result = self.service.draft_send(doc("Call.kt", USER_CALL))
        self.assertTrue(result["ok"], result)
        view = self.service.load_chat(result["chat_id"])
        # Retrofit is off (never imported), so the user's Call was obfuscated
        # and sits in the map: turning Retrofit on would clash with it.
        self.assertIn("Call", view["library_conflicts"].get("retrofit", []))
        self.assertEqual(view["library_packs"], [])


if __name__ == "__main__":
    unittest.main()
