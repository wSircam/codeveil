"""The transport-agnostic service (codeveil/service.py), called directly
without HTTP: configuration, settings, chats, the draft chat, chat
actions, live events through a callback, archived chats, per-chat
locking and error codes. The provider is the local fake of test_api.py.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import KEY, REAL_NAMES, FakeProvider, config_for  # noqa: E402
from test_api import INPUT_DOC  # noqa: E402
from test_live import SSEProvider, live_config  # noqa: E402

from codeveil.errors import AppError, ErrorCode  # noqa: E402
from keyring_stub import put_key, rebind_key  # noqa: E402
from codeveil.service import CodeveilService  # noqa: E402


class BaseService(unittest.TestCase):
    """Temporary home with the fake key and a service over the fake provider."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = os.path.join(tmp.name, "home")
        os.makedirs(self.home)
        self.use(FakeProvider())
        put_key(self.home, "fake", KEY, self.service.config["providers"][0])

    def use(self, fake, config=None):
        self.fake = fake
        self.addCleanup(fake.close)
        config = dict(config or config_for(fake))
        # No parallel title request: it would race with the temp dir cleanup.
        config["auto_title"] = False
        if not hasattr(self, "service"):
            self.service = CodeveilService(self.home, config)
        else:
            self.service.config = config
        rebind_key(self.home, "fake", config["providers"][0])

    def chat(self, **extra):
        data = {"title": "t", "goal": "improve findPets", "terms": []}
        data.update(extra)
        return self.service.create_chat(data)

    def assertAppError(self, code, status, call, *args):
        with self.assertRaises(AppError) as caught:
            call(*args)
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(caught.exception.status, status)
        return caught.exception


class TestConfigAndChats(BaseService):
    def test_config_view(self):
        data = self.service.config_json()
        self.assertEqual(data["providers"][0]["name"], "fake")
        self.assertIs(data["providers"][0]["key_configured"], True)
        self.assertNotIn("baseURL", json.dumps(data))
        self.assertNotIn(KEY, json.dumps(data))
        for key in ("terms_txt", "user_txt", "languages"):
            self.assertIn(key, data)
        for key in ("profiles", "default_profile"):
            self.assertNotIn(key, data)

    def test_create_list_load_delete(self):
        self.assertEqual(self.service.list_chats(), [])
        chat = self.chat()
        self.assertEqual(chat["title"], "t")
        self.assertEqual(chat["goal"], "improve findPets")
        listed = self.service.list_chats()
        self.assertEqual([item["id"] for item in listed], [chat["id"]])
        loaded = self.service.load_chat(chat["id"])
        self.assertEqual(loaded["id"], chat["id"])
        self.assertEqual(loaded["turns"], [])
        self.assertEqual(self.service.delete_chat(chat["id"]), {"ok": True})
        self.assertEqual(self.service.list_chats(), [])
        self.assertAppError(ErrorCode.CHAT_NOT_FOUND, 400, self.service.load_chat, chat["id"])

    def test_list_runs_the_maintenance(self):
        with mock.patch.object(self.service, "maintain") as maintain:
            self.service.list_chats()
        maintain.assert_called_once_with()

    def test_untitled_chat_gets_an_automatic_title(self):
        chat = self.service.create_chat({})
        self.assertEqual(self.service.chat_title(chat["id"]),
                         {"id": chat["id"], "title": chat["title"], "title_auto": True})

    def test_edit_cancels_the_automatic_title(self):
        chat = self.service.create_chat({})
        view = self.service.edit_chat(chat["id"], {"title": "mine", "goal": "g"})
        self.assertEqual((view["title"], view["goal"]), ("mine", "g"))
        self.assertIs(self.service.chat_title(chat["id"])["title_auto"], False)

    def test_reasoning(self):
        chat = self.chat()
        self.assertEqual(self.service.set_reasoning(chat["id"], {"reasoning_effort": "high"}),
                         {"ok": True, "reasoning_effort": "high"})
        self.assertAppError(ErrorCode.INVALID_CHAT_REASONING, 400, self.service.set_reasoning,
                            chat["id"], {"reasoning_effort": "huge"})

    def test_error_codes(self):
        service = self.service
        self.assertAppError(ErrorCode.INVALID_CHAT_ID, 400, service.load_chat, "../x")
        self.assertAppError(ErrorCode.INVALID_CHAT_ID, 400, service.delete_chat, "not valid")
        self.assertAppError(ErrorCode.INVALID_TERMS, 400, service.create_chat, {"terms": "x"})
        chat = self.chat()
        self.assertAppError(ErrorCode.INVALID_FRAGMENT, 400, service.preview, chat["id"],
                            {"message": "m", "fragments": ["not a dict"]})
        self.assertAppError(ErrorCode.EMPTY_SEND, 400, service.send, chat["id"],
                            {"message": "", "fragments": []})
        self.assertAppError(ErrorCode.INVALID_NAME, 400, service.resolve_new, chat["id"],
                            {"name": "../x"})
        self.assertAppError(ErrorCode.BLOCK_NOT_FOUND, 400, service.block, chat["id"], "b99")


class TestDraft(BaseService):
    def test_preview_saves_nothing(self):
        preview = self.service.draft_preview(dict(INPUT_DOC, title="ignored"))
        self.assertTrue(preview["ok"], preview)
        self.assertEqual(self.service.list_chats(), [])
        self.assertEqual(self.fake.received, [])

    def test_send_creates_the_chat(self):
        result = self.service.draft_send(INPUT_DOC)
        self.assertTrue(result["ok"], result)
        chat_id = result["chat_id"]
        self.assertEqual([item["id"] for item in self.service.list_chats()], [chat_id])
        view = self.service.load_chat(chat_id)
        self.assertEqual([t["role"] for t in view["turns"]], ["message", "response"])
        for name in REAL_NAMES:
            self.assertNotIn(name, self.fake.received[0]["raw"])

    def test_failed_send_leaves_nothing(self):
        self.fake.mode = "401"
        result = self.service.draft_send(INPUT_DOC)
        self.assertFalse(result["ok"])
        self.assertIsNone(result["chat_id"])
        self.assertEqual(result["error"]["code"], ErrorCode.PROVIDER_ERROR)
        self.assertEqual(self.service.list_chats(), [])


class TestChatActions(BaseService):
    def test_last_sent_is_the_message_as_it_travelled(self):
        chat = self.chat()
        self.assertIsNone(self.service.last_sent(chat["id"]))
        self.assertTrue(self.service.send(chat["id"], INPUT_DOC)["ok"])
        last = self.service.last_sent(chat["id"])
        travelled = self.fake.received[0]["body"]["messages"][-1]["content"]
        self.assertEqual(last["text"], travelled)
        for real in REAL_NAMES:
            self.assertNotIn(real, last["text"])

    def test_last_sent_prompt_is_the_whole_request(self):
        chat = self.chat()
        self.assertTrue(self.service.send(chat["id"], INPUT_DOC)["ok"])
        self.assertTrue(self.service.send(
            chat["id"], {"message": "And the tests?", "fragments": []})["ok"])
        last = self.service.last_sent(chat["id"])
        body = self.fake.received[-1]["body"]["messages"]
        expected = "\n\n".join("=== %s ===\n%s" % (m["role"], m["content"]) for m in body)
        self.assertEqual(last["prompt"], expected)
        for real in REAL_NAMES:
            self.assertNotIn(real, last["prompt"])
        # The same request in parts, for the boxed view of the Review tab.
        self.assertEqual(last["system"], body[0]["content"])
        self.assertEqual(last["messages"], body[1:])

    def test_prompt_parts_split_the_last_request(self):
        chat = self.chat()
        self.assertIsNone(self.service.prompt_parts(chat["id"]))
        self.assertTrue(self.service.send(chat["id"], INPUT_DOC)["ok"])
        self.assertTrue(self.service.send(
            chat["id"], {"message": "And the tests?", "fragments": []})["ok"])
        result = self.service.prompt_parts(chat["id"])
        parts = result["parts"]
        body = self.fake.received[-1]["body"]["messages"]
        self.assertEqual(parts["header"], len(body[0]["content"]))
        self.assertEqual(parts["message"], len("And the tests?"))
        self.assertEqual(parts["files"] + parts["snippets"], 0)
        self.assertGreater(parts["history"], 0)

    def test_preview_matches_send_and_blocks(self):
        chat = self.chat()
        preview = self.service.preview(chat["id"], INPUT_DOC)
        sent = self.service.send(chat["id"], INPUT_DOC)
        self.assertTrue(sent["ok"], sent)
        self.assertEqual(sent["chat_id"], chat["id"])
        self.assertEqual(self.fake.received[0]["body"]["messages"][1:], preview["messages"])
        view = self.service.load_chat(chat["id"])
        self.assertIn("NEW_age", view["new_pending"])
        block = self.service.block(chat["id"], view["blocks"][0]["block_id"])
        self.assertEqual(block["versions"][0]["code"], INPUT_DOC["fragments"][0]["code"])
        # NEW_ names: ignore, then name another one.
        self.assertEqual(self.service.resolve_new(chat["id"], {"name": "NEW_other"}),
                         {"ok": True})
        self.assertEqual(
            self.service.resolve_new(chat["id"], {"name": "NEW_age", "real_name": "minAge"}),
            {"ok": True, "real_name": "minAge"})
        self.assertEqual(self.service.load_chat(chat["id"])["new_named"], {"NEW_age": "minAge"})

    def test_archived_chat_is_read_only(self):
        chat = self.chat()
        archived = self.service.archive(chat["id"])
        self.assertEqual((archived["ok"], archived["status"]), (True, "archived"))
        self.assertTrue(archived["archived_at"])
        for call, data in ((self.service.preview, INPUT_DOC), (self.service.send, INPUT_DOC),
                           (self.service.set_reasoning, {"reasoning_effort": "low"})):
            self.assertAppError(ErrorCode.CHAT_ARCHIVED, 400, call, chat["id"], data)
        self.assertEqual(self.fake.received, [])
        # Editing the name stays allowed, as today.
        self.service.edit_chat(chat["id"], {"title": "x", "goal": ""})
        unarchived = self.service.unarchive(chat["id"])
        self.assertEqual((unarchived["status"], unarchived["archived_at"]), ("active", None))
        self.assertTrue(self.service.send(chat["id"], INPUT_DOC)["ok"])

    def test_sends_on_one_chat_are_serialized(self):
        """Two concurrent sends on one chat: both turns pairs are kept
        (without the lock the second save would drop the first)."""
        self.use(FakeProvider(delay=0.2))
        chat = self.chat()
        results = []

        def send():
            results.append(self.service.send(chat["id"], INPUT_DOC))

        threads = [threading.Thread(target=send) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(20)
        self.assertEqual([r["ok"] for r in results], [True, True], results)
        roles = [t["role"] for t in self.service.load_chat(chat["id"])["turns"]]
        self.assertEqual(roles, ["message", "response"] * 2)

    def test_writes_wait_for_the_chat_lock(self):
        chat = self.chat()
        done = threading.Event()

        def edit():
            self.service.set_reasoning(chat["id"], {"reasoning_effort": "low"})
            done.set()

        lock = self.service.lock(chat["id"])
        with lock:
            thread = threading.Thread(target=edit)
            thread.start()
            time.sleep(0.2)
            self.assertFalse(done.is_set())
        thread.join(5)
        self.assertTrue(done.is_set())
        self.assertIs(self.service.lock(chat["id"]), lock)


class TestLiveEvents(BaseService):
    def setUp(self):
        super().setUp()
        self.events = []

    def record(self, kind, data):
        self.assertIsInstance(data, dict)
        self.events.append((kind, data))

    def live(self, fake, display="live"):
        self.use(fake, live_config(fake, display))

    def test_progress_then_done(self):
        self.live(SSEProvider())
        chat = self.chat()
        result = self.service.send(chat["id"], INPUT_DOC, on_event=self.record)
        kinds = [kind for kind, _ in self.events]
        self.assertEqual(kinds[-1], "done")
        self.assertEqual(kinds.count("done"), 1)
        self.assertIn("reasoning", kinds)
        self.assertIn("text", kinds)
        self.assertEqual(self.events[-1][1], {"result": result})
        self.assertTrue(result["ok"], result)
        for alias in ("Cls1", "fn1", "fn2", "prop1", "STR_1"):
            self.assertNotIn(alias, json.dumps(self.events[:-1]))
        self.assertTrue(self.fake.received[0]["body"]["stream"])

    def test_draft_live_send(self):
        self.live(SSEProvider())
        result = self.service.draft_send(INPUT_DOC, on_event=self.record)
        self.assertEqual(self.events[-1], ("done", {"result": result}))
        self.assertEqual(result["chat_id"], self.service.list_chats()[0]["id"])

    def test_final_display_streams_stages_and_text_only(self):
        self.live(SSEProvider(), display="final")
        chat = self.chat()
        self.service.send(chat["id"], INPUT_DOC, on_event=self.record)
        kinds = [kind for kind, _ in self.events]
        self.assertEqual(self.events[:2], [("stage", {"stage": "thinking"}),
                                           ("stage", {"stage": "writing"})])
        self.assertNotIn("reasoning", kinds)
        self.assertIn("text", kinds)
        self.assertEqual(kinds[-1], "done")

    def test_streaming_off_only_reports_done(self):
        self.live(SSEProvider(), display="live")
        self.service.config["providers"][0]["stream"] = False
        chat = self.chat()
        self.service.send(chat["id"], INPUT_DOC, on_event=self.record)
        self.assertEqual([kind for kind, _ in self.events], ["done"])

    def test_error_before_the_first_event_raises(self):
        self.live(SSEProvider())
        chat = self.chat()
        self.assertAppError(ErrorCode.EMPTY_SEND, 400, self.service.send, chat["id"],
                            {"message": "", "fragments": []}, self.record)
        self.assertEqual(self.events, [])

    def test_failure_after_the_first_event_is_an_error_event(self):
        self.live(SSEProvider())
        chat = self.chat()

        def failing(kind, data):
            self.record(kind, data)
            if kind != "error" and len(self.events) == 1:
                raise RuntimeError("boom")

        self.assertIsNone(self.service.send(chat["id"], INPUT_DOC, on_event=failing))
        self.assertEqual(self.events[-1], ("error", {"error": {
            "code": ErrorCode.INTERNAL_ERROR, "message": "internal error"}}))
        self.assertEqual(self.service.load_chat(chat["id"])["turns"], [])

    def test_mid_stream_provider_error_is_done_not_ok(self):
        self.live(SSEProvider(error=True))
        chat = self.chat()
        result = self.service.send(chat["id"], INPUT_DOC, on_event=self.record)
        self.assertEqual(self.events[-1], ("done", {"result": result}))
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], ErrorCode.PROVIDER_ERROR)


class TestSettings(BaseService):
    def test_view_post_round_trip(self):
        view = self.service.settings_view()
        self.assertEqual(view["providers"][0]["key"], {"status": "saved", "storage": "keyring"})
        self.assertNotIn(KEY, json.dumps(view))
        body = {
            "providers": [{k: v for k, v in p.items() if k != "key"} for p in view["providers"]],
            "default_model": view["default_model"],
            "timeout": 60,
            "chat_archive_after_days": 5,
            "chat_delete_after_archived_days": 40,
            "terms": ["Acme"],
            "user": ["MyName"],
        }
        saved = self.service.save_settings(body)
        self.assertTrue(saved["ok"])
        self.assertEqual(saved["keys_cleared"], [])
        self.assertEqual(saved["settings"], self.service.settings_view())
        self.assertEqual(saved["settings"]["terms"], ["Acme"])
        self.assertEqual(self.service.config["chat_archive_after_days"], 5)
        self.assertEqual(self.service.config_json()["user_txt"], ["MyName"])

    def test_streaming_switch_round_trip(self):
        view = self.service.settings_view()
        self.assertIs(view["providers"][0]["stream"], True)
        providers = [{k: v for k, v in p.items() if k != "key"} for p in view["providers"]]
        providers[0]["stream"] = False
        saved = self.service.save_settings({"providers": providers,
                                            "default_model": view["default_model"]})
        self.assertTrue(saved["ok"])
        self.assertIs(saved["settings"]["providers"][0]["stream"], False)
        self.assertIs(self.service.config["providers"][0]["stream"], False)
        providers[0]["stream"] = True
        self.service.save_settings({"providers": providers,
                                    "default_model": view["default_model"]})
        # On is the default: it is not written.
        self.assertNotIn("stream", self.service.config["providers"][0])

    def test_invalid_settings_keep_their_status(self):
        error = self.assertAppError(ErrorCode.INVALID_PROVIDERS_LIST, 400,
                                    self.service.save_settings, {"providers": "x"})
        self.assertEqual(error.payload()["code"], ErrorCode.INVALID_PROVIDERS_LIST)

    def test_write_failure_is_500(self):
        with mock.patch("codeveil.configuration.settings.save", side_effect=OSError("disk")):
            self.assertAppError(ErrorCode.SETTINGS_WRITE_FAILED, 500,
                                self.service.save_settings, {})

    def test_keys(self):
        self.assertAppError(ErrorCode.PROVIDER_NOT_SAVED, 400, self.service.save_key,
                            {"provider": "other", "key": "sk-x"})
        saved = self.service.save_key({"provider": "fake", "key": " Bearer sk-new\n"})
        self.assertEqual(saved, {"ok": True, "key": {"status": "saved", "storage": "keyring"}})
        self.assertNotIn("sk-new", json.dumps(saved))
        self.assertEqual(self.service.delete_key("fake")["key"]["status"], "not_configured")
        self.assertAppError(ErrorCode.API_KEY_NOT_FOUND, 404, self.service.delete_key, "fake")
        self.assertAppError(ErrorCode.INVALID_PROVIDER_NAME, 400, self.service.delete_key, "a/b")

    def test_connection(self):
        self.assertEqual(self.service.test_connection({"provider": "fake"}),
                         {"ok": True, "message": "connection OK with fake / model-one"})
        failed = self.service.test_connection({"provider": "missing"})
        self.assertFalse(failed["ok"])
        self.assertEqual(failed["error"]["code"], ErrorCode.PROVIDER_NOT_SAVED)


if __name__ == "__main__":
    unittest.main()
