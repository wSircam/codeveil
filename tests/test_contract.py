"""The typed contract of the service (codeveil/contract.py): CodeveilService
satisfies the CodeveilApi protocol, the TypedDicts match the dicts the
service really returns, and the live events use the LiveEvent kinds.
No HTTP: the service is called directly over the fake providers.
"""

from __future__ import annotations

import inspect
import os
import sys
import typing
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import FakeProvider  # noqa: E402
from test_api import INPUT_DOC  # noqa: E402
from test_live import SSEProvider, live_config  # noqa: E402
from test_service import BaseService  # noqa: E402

from codeveil import contract  # noqa: E402
from codeveil.chat import live  # noqa: E402
from codeveil.errors import AppError, ErrorCode  # noqa: E402
from codeveil.service import CodeveilService  # noqa: E402


def _is_typeddict(hint) -> bool:
    return isinstance(hint, type) and issubclass(hint, dict) and hasattr(hint, "__total__")


def check_shape(value, hint, path="value"):
    """Raises AssertionError if `value` does not match the type hint.

    TypedDicts: every required key present, no key outside the declared
    ones, and each value checked recursively."""
    if hint is typing.Any:
        return
    origin = typing.get_origin(hint)
    args = typing.get_args(hint)
    if origin is typing.Union:
        errors = []
        for option in args:
            try:
                check_shape(value, option, path)
                return
            except AssertionError as error:
                errors.append(str(error))
        raise AssertionError("%s matches no option of %s: %s" % (path, hint, errors))
    if origin is typing.Literal:
        assert value in args, "%s: %r not in %r" % (path, value, args)
        return
    if hint is type(None):
        assert value is None, "%s: expected None, got %r" % (path, value)
        return
    if _is_typeddict(hint):
        assert isinstance(value, dict), "%s: expected a dict, got %r" % (path, value)
        hints = typing.get_type_hints(hint)
        keys = set(value)
        missing = set(hint.__required_keys__) - keys
        extra = keys - set(hints)
        assert not missing, "%s (%s): missing keys %s" % (path, hint.__name__, sorted(missing))
        assert not extra, "%s (%s): undeclared keys %s" % (path, hint.__name__, sorted(extra))
        for key in keys:
            check_shape(value[key], hints[key], "%s.%s" % (path, key))
        return
    if origin in (list, typing.List):
        assert isinstance(value, list), "%s: expected a list, got %r" % (path, value)
        for index, item in enumerate(value):
            check_shape(item, args[0], "%s[%d]" % (path, index))
        return
    if origin in (dict, typing.Dict):
        assert isinstance(value, dict), "%s: expected a dict, got %r" % (path, value)
        for key, item in value.items():
            check_shape(key, args[0], "%s key" % path)
            check_shape(item, args[1], "%s[%r]" % (path, key))
        return
    if hint is float:
        assert isinstance(value, (int, float)) and not isinstance(value, bool), path
        return
    if hint is int:
        assert isinstance(value, int) and not isinstance(value, bool), \
            "%s: expected int, got %r" % (path, value)
        return
    if isinstance(hint, type):
        assert isinstance(value, hint), "%s: expected %s, got %r" % (path, hint.__name__, value)
        return
    raise AssertionError("%s: unsupported hint %r" % (path, hint))


def protocol_methods() -> list:
    return sorted(
        name for name, member in vars(contract.CodeveilApi).items()
        if not name.startswith("_") and inspect.isfunction(member)
    )


def public_methods(cls) -> list:
    return sorted(
        name for name, member in vars(cls).items()
        if not name.startswith("_") and inspect.isfunction(member)
    )


class TestProtocol(unittest.TestCase):
    def test_same_public_methods(self):
        self.assertEqual(public_methods(CodeveilService), protocol_methods())

    def test_signatures_match(self):
        for name in protocol_methods():
            with self.subTest(method=name):
                expected = getattr(contract.CodeveilApi, name)
                actual = getattr(CodeveilService, name)
                want = inspect.signature(expected).parameters
                got = inspect.signature(actual).parameters
                self.assertEqual(list(got), list(want))
                for param in want:
                    self.assertEqual(got[param].kind, want[param].kind, param)
                    self.assertEqual(got[param].default, want[param].default, param)
                self.assertEqual(typing.get_type_hints(actual),
                                 typing.get_type_hints(expected))

    def test_every_method_is_typed(self):
        for name in protocol_methods():
            with self.subTest(method=name):
                method = getattr(contract.CodeveilApi, name)
                params = [p for p in inspect.signature(method).parameters if p != "self"]
                hints = typing.get_type_hints(method)
                self.assertIn("return", hints)
                for param in params:
                    self.assertIn(param, hints)

    def test_instance_satisfies_the_runtime_protocol(self):
        service = CodeveilService(".", {})
        self.assertIsInstance(service, contract.CodeveilApi)


class TestLiveEventEnum(unittest.TestCase):
    def test_values(self):
        self.assertEqual({event.value for event in contract.LiveEvent},
                         {"reasoning", "text", "stage", "done", "error"})
        for event in contract.LiveEvent:
            self.assertIsInstance(event.value, str)
            self.assertEqual(event, event.value)

    def test_progress_kinds_of_the_live_stream(self):
        self.assertEqual(live.KINDS, ("reasoning", "text"))
        self.assertEqual(live.KINDS, tuple(e.value for e in contract.PROGRESS_EVENTS))
        for kind in live.KINDS:
            self.assertIs(type(kind), str)


class TestShapes(BaseService):
    def assertShape(self, value, hint):
        try:
            check_shape(value, hint, hint.__name__ if isinstance(hint, type) else str(hint))
        except AssertionError as error:
            self.fail(str(error))

    def test_config_and_settings(self):
        self.assertShape(self.service.config_json(), contract.ConfigView)
        view = self.service.settings_view()
        self.assertShape(view, contract.SettingsView)
        body = {
            "providers": [{k: v for k, v in p.items() if k != "key"} for p in view["providers"]],
            "default_model": view["default_model"],
            "timeout": 60,
            "chat_archive_after_days": 5,
            "chat_delete_after_archived_days": 40,
            "terms": ["Acme"],
            "user": ["MyName"],
        }
        self.assertShape(body, contract.SettingsRequest)
        self.assertShape(self.service.save_settings(body), contract.SaveSettingsResult)

    def test_keys_and_connection(self):
        self.assertShape(self.service.save_key({"provider": "fake", "key": "sk-new"}),
                         contract.KeyResult)
        self.assertShape(self.service.test_connection({"provider": "fake"}),
                         contract.ConnectionResult)
        failed = self.service.test_connection({"provider": "missing"})
        self.assertShape(failed, contract.ConnectionResult)
        self.assertIn("error", failed)
        self.assertShape(self.service.delete_key("fake"), contract.KeyResult)

    def test_chat_lifecycle(self):
        created = self.service.create_chat({"title": "t", "goal": "g", "terms": ["Acme"]})
        self.assertShape(created, contract.ChatView)
        chat_id = created["id"]
        self.assertShape(self.service.list_chats(), typing.List[contract.ChatListItem])
        self.assertShape(self.service.load_chat(chat_id), contract.ChatView)
        self.assertShape(self.service.chat_title(chat_id), contract.ChatTitle)
        self.assertShape(self.service.edit_chat(chat_id, {"title": "x", "goal": "y"}),
                         contract.ChatView)
        self.assertShape(self.service.set_reasoning(chat_id, {"reasoning_effort": "low"}),
                         contract.ReasoningResult)
        self.assertShape(self.service.set_reasoning(chat_id, {"reasoning_effort": None}),
                         contract.ReasoningResult)
        self.assertShape(self.service.archive(chat_id), contract.ArchiveResult)
        self.assertShape(self.service.unarchive(chat_id), contract.ArchiveResult)
        self.assertShape(self.service.maintain(force=True), contract.MaintenanceResult)
        self.assertShape(self.service.delete_chat(chat_id), contract.OkResult)

    def test_draft_preview_and_send(self):
        self.assertShape(self.service.draft_preview(INPUT_DOC), contract.PreviewResult)
        result = self.service.draft_send(INPUT_DOC)
        self.assertTrue(result["ok"], result)
        self.assertShape(result, contract.SendResult)

    def test_send_load_and_blocks(self):
        chat_id = self.chat()["id"]
        self.assertShape(self.service.preview(chat_id, INPUT_DOC), contract.PreviewResult)
        first = self.service.send(chat_id, INPUT_DOC)
        self.assertTrue(first["ok"], first)
        self.assertShape(first, contract.SendResult)
        self.assertIsNotNone(first["response"])
        fragment = dict(INPUT_DOC["fragments"][0])
        fragment["code"] = fragment["code"] + "\n// changed\n"
        second = self.service.send(chat_id, dict(INPUT_DOC, fragments=[fragment]))
        self.assertShape(second, contract.SendResult)
        view = self.service.load_chat(chat_id)
        self.assertShape(view, contract.ChatView)
        roles = [turn["role"] for turn in view["turns"]]
        self.assertEqual(roles, ["message", "response"] * 2)
        self.assertIsNotNone(view["last_review"])
        block = self.service.block(chat_id, view["blocks"][0]["block_id"])
        self.assertShape(block, contract.BlockView)
        self.assertGreaterEqual(len(block["versions"]), 1)
        self.assertShape(self.service.resolve_new(chat_id, {"name": "NEW_other"}),
                         contract.ResolveNewResult)
        named = self.service.resolve_new(chat_id, {"name": "NEW_age", "real_name": "minAge"})
        self.assertShape(named, contract.ResolveNewResult)
        self.assertEqual(named["real_name"], "minAge")

    def test_failed_send_and_error_payloads(self):
        self.fake.mode = "401"
        result = self.service.draft_send(INPUT_DOC)
        self.assertFalse(result["ok"])
        self.assertShape(result, contract.SendResult)
        self.assertShape(result["error"], contract.ErrorPayload)
        with self.assertRaises(AppError) as caught:
            self.service.load_chat("../x")
        self.assertShape(caught.exception.payload(), contract.ErrorPayload)
        with self.assertRaises(AppError) as caught:
            self.service.save_key({"provider": "fake", "key": "a b"})
        payload = caught.exception.payload()
        self.assertShape(payload, contract.ErrorPayload)
        self.assertIn("params", payload)


class TestLiveEvents(BaseService):
    def setUp(self):
        super().setUp()
        self.events = []

    def record(self, kind, data):
        self.events.append((kind, data))

    def live(self):
        fake = SSEProvider()
        self.use(fake, live_config(fake, "live"))

    def assertEvents(self):
        payloads = {
            contract.LiveEvent.REASONING.value: contract.LiveDelta,
            contract.LiveEvent.TEXT.value: contract.LiveDelta,
            contract.LiveEvent.STAGE.value: contract.LiveStage,
            contract.LiveEvent.DONE.value: contract.LiveDone,
            contract.LiveEvent.ERROR.value: contract.LiveError,
        }
        values = {event.value for event in contract.LiveEvent}
        for kind, data in self.events:
            self.assertIs(type(kind), str)
            self.assertIn(kind, values)
            try:
                check_shape(data, payloads[kind], kind)
            except AssertionError as error:
                self.fail(str(error))
            if payloads[kind] is contract.LiveDelta:
                self.assertEqual(len(data), 1, data)

    def test_live_send_events(self):
        self.live()
        chat_id = self.chat()["id"]
        result = self.service.send(chat_id, INPUT_DOC, on_event=self.record)
        kinds = {kind for kind, _ in self.events}
        self.assertTrue({"reasoning", "text", "done"} <= kinds, kinds)
        self.assertEvents()
        self.assertEqual(self.events[-1], ("done", {"result": result}))
        # The streamed provider reports tokens and reasoning.
        self.assertIsNotNone(result["tokens"])
        view = self.service.load_chat(chat_id)
        check_shape(view, contract.ChatView, "ChatView")
        self.assertIsNotNone(view["tokens"])
        self.assertIn("reasoning", view["turns"][1])
        self.assertIn("tokens", view["turns"][1])

    def test_live_draft_send_events(self):
        self.live()
        self.service.draft_send(INPUT_DOC, on_event=self.record)
        self.assertEqual(self.events[-1][0], contract.LiveEvent.DONE.value)
        self.assertEvents()

    def test_error_event(self):
        self.live()
        chat_id = self.chat()["id"]

        def failing(kind, data):
            self.record(kind, data)
            if kind != "error" and len(self.events) == 1:
                raise RuntimeError("boom")

        self.assertIsNone(self.service.send(chat_id, INPUT_DOC, on_event=failing))
        self.assertEqual(self.events[-1][0], contract.LiveEvent.ERROR.value)
        self.assertEqual(self.events[-1][1]["error"]["code"], ErrorCode.INTERNAL_ERROR)
        self.assertEvents()

    def test_plain_provider_reports_its_answer_at_once(self):
        # A provider that ignores stream=true answers plain JSON: the
        # whole text arrives as one piece.
        self.use(FakeProvider())
        chat_id = self.chat()["id"]
        self.service.send(chat_id, INPUT_DOC, on_event=self.record)
        kinds = [kind for kind, _ in self.events]
        self.assertEqual(kinds[0], "stage")
        self.assertEqual(kinds[-1], "done")
        self.assertEvents()

    def test_streaming_off_reports_only_done(self):
        fake = FakeProvider()
        self.use(fake)
        self.service.config["providers"][0]["stream"] = False
        chat_id = self.chat()["id"]
        self.service.send(chat_id, INPUT_DOC, on_event=self.record)
        self.assertEqual([kind for kind, _ in self.events], ["done"])
        self.assertEvents()


if __name__ == "__main__":
    unittest.main()
