"""Libraries panel of the composer (Files tab of the Context panel).

The panel lists the library packs of the open chat; the files to send
count before they are sent, so a library can be turned off before its
names ever leave the machine. Turning a pack off makes a user class that
shares a library name (Call) travel veiled. Synthetic code only. The
whole module skips without PySide6.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    import PySide6  # noqa: F401
    HAVE_QT = True
except ImportError:  # pragma: no cover - depends on the environment
    HAVE_QT = False

from service_base import FakeProviderService  # noqa: E402

if HAVE_QT:
    from test_desktop_composer import BridgeMixin  # noqa: E402
    from test_desktop_settings import QmlCase  # noqa: E402
    from test_desktop_shell import spin_until  # noqa: E402
    from test_desktop_startup import WINDOW_FIND  # noqa: E402
else:  # pragma: no cover - depends on the environment
    class BridgeMixin:
        pass

    class QmlCase:
        pass

PHONE_CALL = (
    "package com.shop.phone\n\n"
    "import retrofit2.http.GET\n\n"
    "class Call(val number: String) {\n"
    "    fun dial(): Boolean = number.isNotEmpty()\n"
    "}\n"
)


def row(bridge, pack_id):
    return next(item for item in bridge.libraries if item["id"] == pack_id)


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestLibrariesDraft(BridgeMixin, FakeProviderService):

    def test_files_to_send_show_their_libraries(self):
        bridge = self.make_bridge()
        self.assertFalse(any(item["active"] for item in bridge.libraries))
        bridge.saveSnippet(-1, "Call", "kotlin", "", True, PHONE_CALL, "", "")
        retrofit = row(bridge, "retrofit")
        self.assertEqual(retrofit["state"], "pending")
        self.assertTrue(retrofit["active"])
        self.assertEqual(retrofit["conflicts"], ["Call"])
        self.assertEqual(row(bridge, "room")["state"], "available")

    def test_rows_keep_their_place_until_a_send(self):
        bridge = self.make_bridge()
        bridge.saveSnippet(-1, "Plain", "kotlin", "", True, "class Plain\n", "", "")
        order = [item["id"] for item in bridge.libraries]
        bridge.setLibrary("timber", True)
        self.assertEqual([item["id"] for item in bridge.libraries], order)
        self.assertEqual((row(bridge, "timber")["group"], row(bridge, "timber")["state"]),
                         ("other", "manual"))
        bridge.saveSnippet(-1, "Call", "kotlin", "", True, PHONE_CALL, "", "")
        # New files to send build the layout again.
        self.assertNotIn("xctest", [item["id"] for item in bridge.libraries if item["group"] != "hidden"])
        self.assertEqual(row(bridge, "timber")["group"], "main")

    def test_turned_off_before_the_first_send(self):
        bridge = self.make_bridge()
        bridge.saveSnippet(-1, "Call", "kotlin", "", True, PHONE_CALL, "", "")
        bridge.setLibrary("retrofit", False)
        self.assertEqual(row(bridge, "retrofit")["state"], "off")
        bridge.text = "check the dialer"
        bridge.send()
        _, result = self.wait_finished()
        self.assertTrue(result["ok"], result)
        raw = self.fake.received[0]["raw"]
        self.assertNotIn("class Call", raw)
        self.assertNotIn("com.shop", raw)
        chat_id = result["chat_id"]
        self.assertEqual(self.read_chat(chat_id)["packs_off"], ["retrofit"])


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestLibrariesChat(BridgeMixin, FakeProviderService):

    def open_chat(self):
        chat = self.create_chat()
        self.app_state.setOpenChatId(chat["id"])
        self.assertTrue(spin_until(lambda: not self.bridge.isDraft))
        return chat

    def test_choice_is_saved_in_the_chat(self):
        bridge = self.make_bridge()
        chat = self.open_chat()
        bridge.setLibrary("gson", True)
        self.assertEqual(row(bridge, "gson")["state"], "manual")
        self.assertTrue(spin_until(lambda: self.read_chat(chat["id"]).get("packs_on") == ["gson"]))
        bridge.setLibrary("gson", False)
        self.assertTrue(spin_until(lambda: self.read_chat(chat["id"]).get("packs_off") == ["gson"]))

    def test_archived_chat_cannot_change_them(self):
        bridge = self.make_bridge()
        chat = self.create_chat()
        self.call(self.service.archive, chat["id"])
        self.app_state.setOpenChatId(chat["id"])
        self.assertTrue(spin_until(lambda: bridge.archived))
        self.assertFalse(bridge.librariesEnabled)
        bridge.setLibrary("gson", True)
        self.assertEqual(row(bridge, "gson")["state"], "available")


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestLibrariesQml(QmlCase, FakeProviderService):

    def test_card_shows_the_libraries_without_warnings(self):
        for language in ("en", "es"):
            self.open_window(language)
            composer = self.shell.bridges["composer"]
            self.assertTrue(spin_until(lambda: composer.ready))
            self.shell.app_state.showContext("files")
            composer.saveSnippet(-1, "Call", "kotlin", "", True, PHONE_CALL, "", "")
            found = WINDOW_FIND + "return inWindow(contentItem, 'librarySwitch-retrofit') !== null"
            self.assertTrue(self.wait_for(found))
            checked = WINDOW_FIND + "return inWindow(contentItem, 'librarySwitch-retrofit').checked"
            self.assertTrue(self.js(checked))
            composer.setLibrary("retrofit", False)
            self.assertTrue(self.wait_for(WINDOW_FIND + "return !inWindow(contentItem, "
                                                        "'librarySwitch-retrofit').checked"))
            self.assertQuiet()
            self.shell.close()


if __name__ == "__main__":
    unittest.main()
