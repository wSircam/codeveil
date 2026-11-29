"""Reasoning level per chat.

Settings keeps the per-model reasoning_effort as the default level; each
chat may carry its own override (chat JSON "reasoning_effort": low, medium
or high; absent = the model's default). The composer shows a compact
picker next to the model selector; the draft sends its level with the
first message and a created chat saves it with
POST /api/chats/<id>/reasoning. The main send uses the override; the
automatic title request keeps its own setting.
"""

from __future__ import annotations

import json
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import BaseApi, config_for  # noqa: E402
from test_api_server import INPUT_DOC, BaseServerApi  # noqa: E402
from test_auto_title import is_title  # noqa: E402
from test_ui_structure import HTML, between, css_block, function_body, read_web  # noqa: E402

from codeveil.chat.api import send_turn_api  # noqa: E402
from codeveil.chat.chats import Chat, ChatError, chat_reasoning  # noqa: E402
from codeveil.configuration.config import REASONING_EFFORT  # noqa: E402
from codeveil.errors import ErrorCode  # noqa: E402
from codeveil.chat.turns import Fragment  # noqa: E402
from codeveil.chat.views import chat_view  # noqa: E402
from i18n_dicts import load_locale, locale_codes  # noqa: E402


class TestChatField(BaseApi):
    def test_absent_by_default(self):
        self.assertIsNone(self.chat.reasoning_effort)
        self.assertNotIn("reasoning_effort", json.loads(self.chat.to_json()))
        self.assertIsNone(chat_view(self.chat)["reasoning_effort"])

    def test_set_round_trip(self):
        self.chat.reasoning_effort = "high"
        self.store.save(self.chat)
        loaded = self.store.load(self.chat.id)
        self.assertEqual(loaded.reasoning_effort, "high")
        self.assertEqual(json.loads(self.chat_json())["reasoning_effort"], "high")
        self.assertEqual(chat_view(loaded)["reasoning_effort"], "high")

    def test_old_chat_json_without_the_field(self):
        data = json.loads(self.chat.to_json())
        data.pop("reasoning_effort", None)
        chat = Chat.from_json(json.dumps(data))
        self.assertIsNone(chat.reasoning_effort)

    def test_broken_value_on_disk_is_no_override(self):
        for value in ("turbo", 3, ["high"], "default", ""):
            data = json.loads(self.chat.to_json())
            data["reasoning_effort"] = value
            self.assertIsNone(Chat.from_json(json.dumps(data)).reasoning_effort, value)

    def test_validation(self):
        for value in (None, "", "default"):
            self.assertIsNone(chat_reasoning(value))
        for value in ("low", "medium", "high"):
            self.assertEqual(chat_reasoning(value), value)
        for value in ("turbo", "HIGH", 3, True, ["low"]):
            with self.assertRaises(ChatError) as error:
                chat_reasoning(value)
            self.assertEqual(error.exception.code, ErrorCode.INVALID_CHAT_REASONING)


class TestSendPath(BaseApi):
    def send_with(self, fake, model_effort=None):
        config = config_for(fake)
        if model_effort:
            config["providers"][0]["models"][0]["reasoning_effort"] = model_effort
        result = send_turn_api(self.chat, "check fn1", [Fragment("PetRepository.kt", "class A")],
                               None, config, self.home, store=self.store)
        self.assertTrue(result.ok, result.error)
        return fake.received[-1]["body"]

    def test_without_override_the_model_default_applies(self):
        fake = self.provider()
        self.assertNotIn("reasoning_effort", self.send_with(fake))
        self.assertEqual(self.send_with(fake, "low")["reasoning_effort"], "low")

    def test_override_replaces_the_model_default(self):
        fake = self.provider()
        self.chat.reasoning_effort = "high"
        self.assertEqual(self.send_with(fake)["reasoning_effort"], "high")
        self.chat.reasoning_effort = "medium"
        self.assertEqual(self.send_with(fake, "low")["reasoning_effort"], "medium")
        # The override is kept on the chat after the send.
        self.assertEqual(self.store.load(self.chat.id).reasoning_effort, "medium")

    def test_override_on_anthropic(self):
        fake = self.provider(kind="anthropic")
        self.chat.reasoning_effort = "low"
        body = self.send_with(fake)
        self.assertEqual(body["thinking"], {"type": "enabled", "budget_tokens": 1024})


class TestReasoningApi(BaseServerApi):
    def new_chat(self):
        return self.post("/api/chats", {"title": "t"})

    def chat_file(self, chat_id):
        path = os.path.join(self.home, "chats", chat_id + ".json")
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)

    def test_set_and_clear(self):
        chat = self.new_chat()
        self.assertIsNone(chat["reasoning_effort"])
        before = self.chat_file(chat["id"])["updated"]
        data = self.post("/api/chats/%s/reasoning" % chat["id"], {"reasoning_effort": "high"})
        self.assertEqual(data, {"ok": True, "reasoning_effort": "high"})
        self.assertEqual(self.get("/api/chats/" + chat["id"])["reasoning_effort"], "high")
        # A setting, not activity.
        self.assertEqual(self.chat_file(chat["id"])["updated"], before)
        for clear in ({"reasoning_effort": None}, {"reasoning_effort": "default"}, {}):
            self.post("/api/chats/%s/reasoning" % chat["id"], {"reasoning_effort": "low"})
            data = self.post("/api/chats/%s/reasoning" % chat["id"], clear)
            self.assertIsNone(data["reasoning_effort"])
            self.assertNotIn("reasoning_effort", self.chat_file(chat["id"]))

    def test_invalid_value(self):
        chat = self.new_chat()
        data = self.post("/api/chats/%s/reasoning" % chat["id"],
                         {"reasoning_effort": "turbo"}, expected=400)
        self.assertEqual(data["error"]["code"], ErrorCode.INVALID_CHAT_REASONING)
        self.assertIsNone(self.get("/api/chats/" + chat["id"])["reasoning_effort"])

    def test_archived_chat_is_read_only(self):
        chat = self.new_chat()
        self.post("/api/chats/%s/archive" % chat["id"], {})
        data = self.post("/api/chats/%s/reasoning" % chat["id"],
                         {"reasoning_effort": "high"}, expected=400)
        self.assertEqual(data["error"]["code"], ErrorCode.CHAT_ARCHIVED)

    def test_send_uses_the_saved_level(self):
        chat = self.new_chat()
        self.post("/api/chats/%s/reasoning" % chat["id"], {"reasoning_effort": "medium"})
        data = self.post("/api/chats/%s/send" % chat["id"], dict(INPUT_DOC))
        self.assertTrue(data["ok"], data)
        self.assertEqual(self.fake.received[-1]["body"]["reasoning_effort"], "medium")

    def test_draft_sends_its_level_with_the_first_message(self):
        data = self.post("/api/chats/new/send", dict(INPUT_DOC, reasoning_effort="high"))
        self.assertTrue(data["ok"], data)
        self.assertEqual(self.get("/api/chats/" + data["chat_id"])["reasoning_effort"], "high")
        deadline = time.monotonic() + 5
        while len(self.fake.received) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        main = [r["body"] for r in self.fake.received if not is_title(r["body"])]
        titles = [r["body"] for r in self.fake.received if is_title(r["body"])]
        self.assertEqual([b["reasoning_effort"] for b in main], ["high"])
        # The automatic title request keeps its own setting.
        self.assertEqual(len(titles), 1)
        self.assertNotIn("reasoning_effort", titles[0])

    def test_draft_without_level_uses_the_model_default(self):
        data = self.post("/api/chats/new/send", dict(INPUT_DOC, reasoning_effort=None))
        self.assertTrue(data["ok"], data)
        self.assertIsNone(self.get("/api/chats/" + data["chat_id"])["reasoning_effort"])

    def test_draft_with_an_invalid_level_creates_nothing(self):
        for action in ("send", "preview"):
            data = self.post("/api/chats/new/" + action,
                             dict(INPUT_DOC, reasoning_effort="max"), expected=400)
            self.assertEqual(data["error"]["code"], ErrorCode.INVALID_CHAT_REASONING)
        self.assertFalse(os.path.isdir(os.path.join(self.home, "chats"))
                         and os.listdir(os.path.join(self.home, "chats")))


class TestPicker(unittest.TestCase):
    def test_next_to_the_model_selector_in_the_toolbar(self):
        box = between('<div class="composer-toolbar">', '<div class="send-group">')
        order = [box.index('id="%s"' % ident)
                 for ident in ("model-selector", "reasoning-selector", "btn-tokens")]
        self.assertEqual(order, sorted(order))
        self.assertIn('<label for="reasoning-selector" class="sr-only" data-i18n="reasoning.label">',
                      box)
        self.assertRegex(box, r'<select id="reasoning-selector" class="reasoning-selector"\s+'
                              r'data-i18n-title="reasoning.title"')
        # Inside the collapsible composer: hidden with it in an archived chat.
        self.assertIn('id="reasoning-selector"', between('id="composer-collapse"', 'id="startup-announce"'))

    def test_wiring(self):
        chats = read_web("chats.js")
        self.assertIn('var REASONING_LEVELS = ["default", "low", "medium", "high"];', chats)
        paint = function_body(chats, "paintReasoning")
        self.assertIn("isArchived(state.chat)", paint)
        self.assertIn("selector.disabled", paint)
        self.assertIn("paintReasoning();", function_body(chats, "updateButtons"))
        self.assertIn("reasoning_effort: chat.reasoning_effort || null",
                      function_body(chats, "draftData"))
        self.assertIn("reasoning_effort: null", function_body(chats, "draftChat"))
        change = function_body(chats, "changeReasoning")
        self.assertIn('"/reasoning"', change)
        self.assertIn("if (chat.draft) { return; }", change)
        self.assertIn('$("reasoning-selector").addEventListener("change"', read_web("app.js"))

    def test_compact_style_in_its_own_block(self):
        css = read_web("style.css")
        block = css_block(css, ".reasoning-selector")
        for rule in ("min-width: 0", "flex: 0 1 auto", "text-overflow: ellipsis"):
            self.assertIn(rule, block)

    def test_level_texts_in_every_dictionary(self):
        for code in locale_codes():
            words = load_locale(code)["messages"]
            for value in REASONING_EFFORT:
                self.assertIn("reasoning." + value, words, code)
            self.assertIn("{level}", words["reasoning.defaultWith"], code)
            self.assertIn("errors.invalid_chat_reasoning", words, code)


if __name__ == "__main__":
    unittest.main()
