"""NEW_ names named with their real name, versions of the chat
fragments (service.block).

Fictional domain: the pet shop of test_api.py. The AI answers with
NEW_age; the human names it minAge.
"""

from __future__ import annotations

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from service_base import FakeProviderService  # noqa: E402
from test_api import CODE, INPUT_DOC, BaseApi  # noqa: E402

from codeveil.chat.api import preview_turn_api  # noqa: E402
from codeveil.chat.chats import BlockRecord, ChatError  # noqa: E402
from codeveil.errors import ErrorCode  # noqa: E402
from codeveil.chat.turns import Fragment  # noqa: E402
from codeveil.core.mapping import Mapping  # noqa: E402
from codeveil.core.naming import name_new, validate  # noqa: E402
from codeveil.core.report import check_roundtrip  # noqa: E402
from codeveil.core.restore import restore_filename, restore_prose  # noqa: E402
from codeveil.chat.views import _changes, block_view, chat_view  # noqa: E402

from codeveil import languages  # noqa: E402

# There is no default language: the Kotlin lexer is named explicitly.
KOTLIN = languages.by_id("kotlin")

# The human already renamed NEW_age in their project and sends the new code.
CODE_RENAMED = CODE.replace(
    "fun findPets(species: String)", "fun findPets(species: String, minAge: Int)"
)
# Or has not renamed it yet: sends the NEW_ as it is.
CODE_WITH_NEW = CODE.replace(
    "fun findPets(species: String)", "fun findPets(species: String, NEW_age: Int)"
)


class TestMapping(unittest.TestCase):
    def test_name_and_serialize(self):
        mapping = Mapping()
        mapping.ensure_symbol("Pet", "Cls")
        mapping.assign_new_name("minAge", "NEW_age", "prop")
        self.assertEqual(mapping.assigned_new_names(), {"NEW_age": "minAge"})
        self.assertEqual(mapping.alias_of("minAge"), "NEW_age")
        self.assertEqual(mapping.ensure_symbol("minAge", "prop"), "NEW_age")
        loaded = Mapping.from_json(mapping.to_json())
        self.assertEqual(loaded.assigned_new_names(), {"NEW_age": "minAge"})
        # The counters do not move: NEW_age is not a numbered alias.
        self.assertEqual(loaded.counters["prop"], 0)

    def test_restore_prose_and_file(self):
        mapping = Mapping()
        mapping.assign_new_name("minAge", "NEW_age", "prop")
        mapping.assign_new_name("Validator", "NEW_Validator", "Cls")
        restored = restore_prose("use NEW_age and NEW_other", mapping)
        self.assertEqual(restored.text, "use minAge and NEW_other")
        self.assertEqual(restored.new_names, {"NEW_other": 1})
        self.assertEqual(restore_filename("NEW_Validator.kt", mapping), "Validator.kt")
        self.assertEqual(restore_filename("NEW_Other.kt", mapping), "NEW_Other.kt")

    def test_round_trip_with_unnamed_new(self):
        mapping = Mapping()
        mapping.assign_new_name("minAge", "NEW_age", "prop")
        self.assertIsNone(check_roundtrip("val x = NEW_age", "val x = NEW_age", mapping, KOTLIN))
        self.assertIsNone(check_roundtrip("val x = minAge", "val x = NEW_age", mapping, KOTLIN))
        self.assertIsNotNone(check_roundtrip("val x = other", "val x = NEW_age", mapping, KOTLIN))


class TestValidate(BaseApi):
    def setUp(self):
        super().setUp()
        self.chat.mapping.ensure_symbol("Pet", "Cls")
        self.chat.terms = ["Acme"]
        # A NEW_ is named in a chat with code: its Kotlin block decides
        # which lists apply (there is no default language).
        self.chat.blocks.append(BlockRecord(block_id="b1", filename_real="Pet.kt"))

    def error(self, new, real):
        with self.assertRaises(ChatError) as context:
            validate(self.chat, new, real)
        return context.exception

    def test_clear_errors(self):
        cases = (
            ("NEW_age", "  ", ErrorCode.REAL_NAME_REQUIRED, "type the real name"),
            ("NEW_age", "min age", ErrorCode.INVALID_REAL_NAME, "invalid real name"),
            ("NEW_age", "1age", ErrorCode.INVALID_REAL_NAME, "invalid real name"),
            ("NEW_age", "min-age", ErrorCode.INVALID_REAL_NAME, "invalid real name"),
            ("NEW_age", "NEW_age2", ErrorCode.REAL_NAME_STARTS_WITH_NEW, "NEW_"),
            ("NEW_age", "fn12", ErrorCode.REAL_NAME_ALIAS_SHAPE, "alias shape"),
            ("NEW_age", "Pet", ErrorCode.REAL_NAME_IN_USE, "already a name in the chat"),
            ("NEW_age", "AcmeValidator", ErrorCode.REAL_NAME_HAS_TERM, "sensitive term"),
            ("NEW_age", "fun", ErrorCode.REAL_NAME_RESERVED_WORD, "reserved word"),
            ("NEW_age", "String", ErrorCode.REAL_NAME_PUBLIC, "would travel unobfuscated"),
            ("NEW_age", "ab", ErrorCode.REAL_NAME_PUBLIC, "would travel unobfuscated"),
            ("age", "minAge", ErrorCode.INVALID_NEW_NAME, "invalid NEW_ name"),
        )
        for new, real, code, text in cases:
            with self.subTest(real=real):
                error = self.error(new, real)
                self.assertEqual(error.code, code)
                self.assertIn(text, str(error))

    def test_not_twice_nor_two_names(self):
        self.chat.resolved_new.append("NEW_age")
        self.assertEqual(name_new(self.chat, "NEW_age", " minAge "), "minAge")
        self.assertNotIn("NEW_age", self.chat.resolved_new)
        error = self.error("NEW_age", "otherAge")
        self.assertEqual(error.code, ErrorCode.NEW_NAME_ALREADY_NAMED)
        self.assertIn("already has a real name", str(error))
        # Another NEW_ cannot take the same real name.
        self.assertIn("already a name in the chat", str(self.error("NEW_other", "minAge")))


class TestApiRoundTrip(BaseApi):
    """Saved response with NEW_age -> shown as minAge; the human code with
    minAge travels as NEW_age (never in the clear)."""

    def setUp(self):
        super().setUp()
        fake = self.provider()
        self.assertTrue(self.send(fake).ok)
        self.assertIn("NEW_age", chat_view(self.chat)["new_pending"])
        name_new(self.chat, "NEW_age", "minAge")
        self.store.save(self.chat)

    def test_saved_response_is_shown_with_the_real_name(self):
        chat = self.store.load(self.chat.id)
        view = chat_view(chat)
        code = [s for s in view["turns"][1]["segments"] if s["type"] == "code"][0]
        self.assertIn("fun findPets(species: String, minAge: Int)", code["code"])
        self.assertIn("minAge", view["turns"][1]["text"])
        self.assertNotIn("NEW_age", view["turns"][1]["text"])
        self.assertNotIn("NEW_age", view["new_pending"])
        self.assertEqual(view["new_named"], {"NEW_age": "minAge"})
        # On disk the response stays obfuscated.
        self.assertIn("NEW_age", self.chat_json())

    def test_human_code_travels_as_new(self):
        preview = preview_turn_api(
            self.chat, "now use minAge in the filter",
            [Fragment("PetRepository.kt", CODE_RENAMED)],
        )
        self.assertTrue(preview.ok, preview.error)
        self.assertIn("NEW_age: Int", preview.text)
        self.assertIn("use NEW_age in the filter", preview.text)
        self.assertNotIn("minAge", preview.text)
        self.assertNotIn("minAge", json.dumps(preview.messages))

    def test_real_send_and_next_response(self):
        fake = self.provider()
        result = self.send(fake, message="done with minAge",
                           fragments=[Fragment("PetRepository.kt", CODE_RENAMED)])
        self.assertTrue(result.ok, result.error)
        self.assertNotIn("minAge", fake.received[0]["raw"])
        self.assertIn("NEW_age", fake.received[0]["raw"])
        # The new response (again with NEW_age) comes back with the real name.
        self.assertIn("minAge", result.response["text"])

    def test_code_with_unnamed_new_does_not_block(self):
        preview = preview_turn_api(
            self.chat, "", [Fragment("PetRepository.kt", CODE_WITH_NEW)],
        )
        self.assertTrue(preview.ok, preview.error)
        self.assertFalse(preview.blocking)
        self.assertIn("NEW_age: Int", preview.text)


class TestBlockView(BaseApi):
    def test_restored_versions_and_diff(self):
        fake = self.provider()
        self.assertTrue(self.send(fake).ok)
        self.assertTrue(self.send(
            fake, message="another",
            fragments=[Fragment("PetRepository.kt", CODE_RENAMED)]).ok)
        view = chat_view(self.chat)
        self.assertNotIn("origin", view["blocks"][0])
        self.assertEqual(view["blocks"][0]["version_count"], 2)
        data = block_view(self.chat, view["blocks"][0]["block_id"])
        self.assertEqual(data["filename_real"], "PetRepository.kt")
        v1, v2 = data["versions"]
        self.assertEqual((v1["n"], v1["message"], v2["n"], v2["message"]), (1, 1, 2, 2))
        self.assertEqual(v1["code"], CODE)
        self.assertIn("minAge", v2["code"])
        self.assertNotIn("findPets", v2["sent"])
        self.assertIsNone(v1["changes"])
        types = [c["type"] for c in v2["changes"]]
        self.assertIn("added", types)
        self.assertIn("removed", types)
        added = [c["text"] for c in v2["changes"] if c["type"] == "added"]
        self.assertTrue(any("minAge" in line for line in added))

    def test_unknown_block(self):
        with self.assertRaises(ChatError) as caught:
            block_view(self.chat, "b99")
        self.assertEqual(caught.exception.code, ErrorCode.BLOCK_NOT_FOUND)

    def test_changes_summarizes_unchanged_lines(self):
        old = "\n".join("l%d" % n for n in range(20))
        new = old.replace("l10", "X")
        changes = _changes(old, new)
        self.assertEqual(changes[0], {"type": "skip", "text": "7 unchanged lines"})
        self.assertEqual([c["type"] for c in changes].count("removed"), 1)
        self.assertEqual(changes[-1], {"type": "skip", "text": "6 unchanged lines"})


class TestService(FakeProviderService):
    def sent_chat(self):
        chat = self.call(self.service.create_chat,
                         {"title": "t", "goal": "improve findPets", "terms": []})
        self.assertTrue(self.call(self.service.send, chat["id"], INPUT_DOC)["ok"])
        return chat["id"]

    def resolve(self, chat_id, data, expected=200):
        return self.call(self.service.resolve_new, chat_id, data, expected=expected)

    def test_name_a_new_name(self):
        chat_id = self.sent_chat()
        error = self.resolve(chat_id, {"name": "NEW_age", "real_name": "1x"}, 400)
        self.assertEqual(error["error"]["code"], ErrorCode.INVALID_REAL_NAME)
        self.assertIn("invalid real name", error["error"]["message"])
        error = self.resolve(chat_id, {"name": "NEW_age", "real_name": ""}, 400)
        self.assertEqual(error["error"]["code"], ErrorCode.REAL_NAME_REQUIRED)
        self.assertEqual(error["error"]["message"], "type the real name")
        ok = self.resolve(chat_id, {"name": "NEW_age", "real_name": "minAge"})
        self.assertEqual(ok, {"ok": True, "real_name": "minAge"})
        view = self.call(self.service.load_chat, chat_id)
        self.assertNotIn("NEW_age", view["new_pending"])
        self.assertEqual(view["new_named"], {"NEW_age": "minAge"})
        # Ignoring still works without real_name.
        self.assertEqual(self.resolve(chat_id, {"name": "NEW_other"}), {"ok": True})
        bad = self.resolve(chat_id, {"name": "../x"}, 400)
        self.assertEqual(bad["error"]["code"], ErrorCode.INVALID_NAME)

    def test_block_versions(self):
        chat_id = self.sent_chat()
        view = self.call(self.service.load_chat, chat_id)
        block_id = view["blocks"][0]["block_id"]
        data = self.call(self.service.block, chat_id, block_id)
        self.assertEqual(data["versions"][0]["code"], INPUT_DOC["fragments"][0]["code"])
        for block in ("b99", "x1"):
            error = self.call(self.service.block, chat_id, block, expected=400)
            self.assertEqual(error["error"]["code"], ErrorCode.BLOCK_NOT_FOUND, block)
        error = self.call(self.service.block, "not-valid", "b1", expected=400)
        self.assertEqual(error["error"]["code"], ErrorCode.INVALID_CHAT_ID)


if __name__ == "__main__":
    unittest.main()
