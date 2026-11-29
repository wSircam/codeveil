"""Tests for the chat profiles (Android: Kotlin + XML; iOS: Swift).

The profile is chosen when the chat is created and never changes: it
decides which extensions a submission accepts, which allowlist lists may
be activated and how the submission is described in the system message.
Fictional names.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from codeveil.chat.api import preview_turn_api
from codeveil.errors import ErrorCode
from codeveil.chat.turns import Fragment, _build_allowlist
from codeveil.chat.chats import BlockRecord, Chat, ChatError, ChatStore
from codeveil.languages import profiles
from codeveil.core.textproc import Options
from codeveil.chat.views import chat_view
from service_base import ServiceHome  # noqa: E402

KOTLIN = Fragment("Payment.kt", "class Payment(val destination: String)")
SWIFT = Fragment("Payment.swift", "struct Payment { let payee: String }")
XML = Fragment(
    "activity_payment.xml",
    '<TextView xmlns:android="http://schemas.android.com/apk/res/android"\n'
    '    android:id="@+id/tv_payment" />',
)


def _chat(home, profile=None):
    return ChatStore(home).create("t", "goal", [], profile)


class Registry(unittest.TestCase):
    def test_bundled_profiles(self):
        self.assertEqual([p.id for p in profiles.all_profiles()], ["android", "ios"])
        self.assertEqual(profiles.default().id, "android")
        self.assertEqual(profiles.ANDROID.extensions(), [".kt", ".kts", ".java", ".gradle", ".groovy", ".xml"])
        self.assertEqual(profiles.IOS.extensions(), [".swift"])

    def test_for_config(self):
        self.assertEqual(profiles.for_config(), [
            {"id": "android", "name": "Android (Kotlin, Java, Gradle + XML)",
             "extensions": [".kt", ".kts", ".java", ".gradle", ".groovy", ".xml"]},
            {"id": "ios", "name": "iOS (Swift)", "extensions": [".swift"]},
        ])

    def test_unknown_language_is_not_registered(self):
        bad = profiles.Profile("x", "X", ("cobol",), "COBOL", "cobol", "NEW_x")
        with self.assertRaises(ValueError):
            profiles.register(bad)
        self.assertIsNone(profiles.by_id("x"))

    def test_accepts(self):
        self.assertTrue(profiles.ANDROID.accepts("A.kt"))
        self.assertTrue(profiles.ANDROID.accepts("a.XML"))
        self.assertFalse(profiles.ANDROID.accepts("A.swift"))
        self.assertTrue(profiles.IOS.accepts("A.swift"))
        self.assertFalse(profiles.IOS.accepts("A.kt"))
        # Without an extension it is Kotlin: it is not iOS.
        self.assertFalse(profiles.IOS.accepts("File"))


class Model(unittest.TestCase):
    def test_android_by_default(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertEqual(_chat(home).profile, "android")

    def test_create_with_profile(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertEqual(_chat(home, "ios").profile, "ios")
            self.assertEqual(_chat(home, " IOS ").profile, "ios")

    def test_invalid_profile(self):
        with tempfile.TemporaryDirectory() as home:
            for bad in ("windows", "", "kotlin"):
                with self.assertRaises(ChatError) as error:
                    _chat(home, bad)
                self.assertEqual(error.exception.code, ErrorCode.INVALID_CHAT_PROFILE)
                self.assertEqual(str(error.exception), "invalid chat profile")

    def test_json_round_trip(self):
        with tempfile.TemporaryDirectory() as home:
            store = ChatStore(home)
            chat = _chat(home, "ios")
            store.save(chat)
            loaded = store.load(chat.id)
            self.assertEqual(loaded.profile, "ios")
            self.assertEqual(loaded.to_json(), chat.to_json())
            self.assertEqual(store.list()[0]["profile"], "ios")

    def test_old_chat_without_field_is_android(self):
        with tempfile.TemporaryDirectory() as home:
            data = json.loads(_chat(home, "ios").to_json())
            del data["profile"]
            self.assertEqual(Chat.from_json(json.dumps(data)).profile, "android")

    def test_view_includes_profile(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertEqual(chat_view(_chat(home, "ios"))["profile"], "ios")


class Submission(unittest.TestCase):
    def test_api_rejects_extension_outside_the_profile(self):
        with tempfile.TemporaryDirectory() as home:
            with self.assertRaises(ChatError) as error:
                preview_turn_api(_chat(home), "review", [KOTLIN, SWIFT])
            self.assertIn("this chat is Android (Kotlin, Java, Gradle + XML): .swift is not allowed",
                          str(error.exception))
            with self.assertRaises(ChatError) as error:
                preview_turn_api(_chat(home, "ios"), "review", [KOTLIN])
            self.assertIn("this chat is iOS (Swift): .kt is not allowed",
                          str(error.exception))

    def test_profile_accepts_its_languages(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertTrue(preview_turn_api(_chat(home), "review", [KOTLIN, XML]).ok)
            self.assertTrue(preview_turn_api(_chat(home, "ios"), "review", [SWIFT]).ok)


class AllowlistPerProfile(unittest.TestCase):
    """Only the lists of the profile languages present in the chat or in the
    submission count (see turns._build_allowlist)."""

    def _with_old_block(self, home, profile, name):
        chat = _chat(home, profile)
        chat.blocks.append(BlockRecord("b1", name, "", "File1", False, False, []))
        return chat

    def test_android_does_not_keep_swift(self):
        with tempfile.TemporaryDirectory() as home:
            chat = self._with_old_block(home, "android", "Old.swift")
            allowlist = _build_allowlist(chat, Options(), [KOTLIN])
            self.assertEqual(allowlist.languages, ("kotlin",))
            for name in ("guard", "struct", "UIViewController"):
                self.assertFalse(allowlist.keeps(name), name)
            self.assertTrue(allowlist.keeps("setContentView"))

    def test_ios_does_not_keep_kotlin_or_android(self):
        with tempfile.TemporaryDirectory() as home:
            chat = self._with_old_block(home, "ios", "Old.kt")
            allowlist = _build_allowlist(chat, Options(), [SWIFT])
            self.assertEqual(allowlist.languages, ("swift",))
            for name in ("setContentView", "findViewById", "destination"):
                self.assertFalse(allowlist.keeps(name), name)
            self.assertTrue(allowlist.keeps("guard"))

    def test_kotlin_only_does_not_activate_the_xml_lists(self):
        # Activating the whole profile would leave `destination` (an XML
        # attribute) unobfuscated in the Kotlin code.
        with tempfile.TemporaryDirectory() as home:
            allowlist = _build_allowlist(_chat(home), Options(), [KOTLIN])
            self.assertEqual(allowlist.languages, ("kotlin",))
            self.assertFalse(allowlist.keeps("destination"))
            preview = preview_turn_api(_chat(home), "review", [KOTLIN])
            self.assertNotIn("destination", preview.text)

    def test_with_xml_activates_xml(self):
        with tempfile.TemporaryDirectory() as home:
            allowlist = _build_allowlist(_chat(home), Options(), [KOTLIN, XML])
            self.assertEqual(allowlist.languages, ("kotlin", "xml"))


class Service(ServiceHome):
    def test_config_exposes_profiles(self):
        data = self.call(self.service.config_json)
        self.assertEqual(data["default_profile"], "android")
        self.assertEqual([p["id"] for p in data["profiles"]], ["android", "ios"])
        self.assertEqual(data["profiles"][1]["extensions"], [".swift"])

    def test_create_with_profile_and_edit_does_not_change_it(self):
        chat = self.call(self.service.create_chat,
                         {"title": "t", "goal": "g", "mode": "api", "profile": "ios"})
        self.assertEqual(chat["profile"], "ios")
        view = self.call(self.service.edit_chat, chat["id"],
                         {"title": "x", "goal": "y", "profile": "android"})
        self.assertEqual(view["profile"], "ios")
        self.assertEqual(self.read_chat(chat["id"])["profile"], "ios")
        self.assertEqual(self.call(self.service.list_chats)[0]["profile"], "ios")

    def test_create_without_profile_is_android(self):
        self.assertEqual(self.create_chat()["profile"], "android")

    def test_create_with_invalid_profile(self):
        data = self.call(self.service.create_chat,
                         {"title": "t", "mode": "api", "profile": "windows"}, expected=400)
        self.assertEqual(data["error"]["code"], ErrorCode.INVALID_CHAT_PROFILE)


if __name__ == "__main__":
    unittest.main()
