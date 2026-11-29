"""Tests of codeveil.ui_logic.compose (ports of the pure parts of web/chats.js,
preview.js, live.js, blocks.js and title.js)."""

import unittest

from codeveil.ui_logic import compose
from codeveil.ui_logic.messages import msg

CONFIG = {
    "default_profile": "ios",
    "terms_txt": ["secret"],
    "user_txt": ["Ana", "secret"],
    "default_model": {"provider": "p", "model": "m2"},
    "providers": [
        {"name": "p", "models": [{"id": "m1", "name": "One"},
                                 {"id": "m2", "reasoning_display": "live", "reasoning_effort": "high"}]},
        {"name": "q", "models": ["plain"]},
    ],
}


class DraftTests(unittest.TestCase):
    def test_draft_chat(self):  # draftChat
        draft = compose.draft_chat(CONFIG)
        self.assertEqual((draft["id"], draft["draft"], draft["profile"], draft["terms"]),
                         ("new", True, "ios", ["secret"]))
        draft["terms"].append("x")
        self.assertEqual(CONFIG["terms_txt"], ["secret"])  # a copy
        self.assertEqual(compose.draft_chat(None)["profile"], "android")

    def test_draft_data(self):  # draftData
        draft = compose.draft_chat(CONFIG)
        draft["reasoning_effort"] = "low"
        self.assertEqual(compose.draft_data(draft),
                         {"profile": "ios", "terms": ["secret"], "reasoning_effort": "low"})
        self.assertEqual(compose.draft_data({"id": "x"}), {})
        self.assertEqual(compose.draft_data(None), {})

    def test_model_values(self):  # chosenModel, modelId, fillModelSelector
        self.assertEqual(compose.split_model_value("p\x00m1"), {"provider": "p", "model": "m1"})
        self.assertEqual(compose.split_model_value(""), {"provider": None, "model": None})
        self.assertEqual(compose.model_id("plain"), "plain")
        self.assertEqual(compose.model_id({"id": 7}), "7")
        self.assertEqual(compose.model_id({}), "")
        options = compose.model_options(CONFIG)
        self.assertEqual([o["label"] for o in options], ["p / One", "p / m2", "q / plain"])
        self.assertEqual(compose.default_model_value(CONFIG), "p\x00m2")
        self.assertIsNone(compose.default_model_value({"default_model": {"provider": "z", "model": "k"},
                                                       "providers": []}))
        self.assertEqual(compose.model_options({}), [])

    def test_model_data_and_live(self):  # modelData, isLiveModel
        chosen = {"provider": "p", "model": "m2"}
        self.assertEqual(compose.model_data(CONFIG, chosen)["id"], "m2")
        self.assertEqual(compose.model_data(CONFIG, {"provider": None})["id"], "m2")  # default
        self.assertIsNone(compose.model_data(CONFIG, {"provider": "p", "model": "zz"}))
        self.assertIsNone(compose.model_data(CONFIG, {"provider": "nope", "model": "m"}))
        self.assertTrue(compose.is_live_model(CONFIG, chosen))
        self.assertFalse(compose.is_live_model(CONFIG, {"provider": "p", "model": "m1"}))

    def test_reasoning(self):  # modelDefaultLevel, chatReasoningValue, reasoningOptionText
        self.assertEqual(compose.model_default_level(CONFIG, {"provider": "p", "model": "m2"}), "high")
        self.assertEqual(compose.model_default_level(CONFIG, {"provider": "p", "model": "m1"}), "default")
        self.assertEqual(compose.chat_reasoning_value({"reasoning_effort": "low"}), "low")
        self.assertEqual(compose.chat_reasoning_value({"reasoning_effort": "bogus"}), "default")
        self.assertEqual(compose.chat_reasoning_value(None), "default")
        self.assertEqual(compose.reasoning_option_text("medium", "high"), msg("reasoning.medium"))
        self.assertEqual(compose.reasoning_option_text("default", "high"),
                         msg("reasoning.defaultWith", level=msg("reasoning.high")))
        self.assertEqual(compose.reasoning_option_text("default", "default"), msg("reasoning.default"))


class PreviewTests(unittest.TestCase):
    def test_restored_text(self):  # restoredText
        self.assertEqual(compose.restored_text("", "sent"), "sent")
        self.assertEqual(compose.restored_text("  ", "sent"), "sent")
        self.assertEqual(compose.restored_text(None, None), "")
        self.assertEqual(compose.restored_text("same", "same"), "same")
        self.assertEqual(compose.restored_text("new", "sent"), "sent\n\nnew")
        self.assertEqual(compose.restored_text("new", ""), "new")

    def test_preview_segments_without_messages(self):  # previewSegments
        segments = compose.preview_segments({"markdown": "md"})
        self.assertEqual(segments, [{"key": "new", "title": msg("preview.segmentNew"),
                                     "text": "md", "open": True}])

    def test_preview_segments(self):
        data = {"system": "sys", "messages": [{"role": "human", "content": "a"},
                                              {"role": "response", "content": "b"},
                                              {"role": "human", "content": "last"}]}
        segments = compose.preview_segments(data)
        self.assertEqual([s["key"] for s in segments], ["header", "previous", "new"])
        self.assertEqual(segments[1]["text"], "=== human ===\na\n\n=== response ===\nb")
        self.assertEqual((segments[2]["text"], segments[2]["open"], segments[0]["open"]), ("last", True, False))
        single = compose.preview_segments({"messages": [{"role": "human", "content": "x"}]})
        self.assertEqual([s["key"] for s in single], ["header", "new"])

    def test_preload_terms_dedupes(self):  # preloadTerms
        self.assertEqual(compose.preload_terms({"terms": ["a", "", "secret"]}, CONFIG),
                         ["a", "secret", "Ana"])

    def test_match_context(self):  # matchContext
        text = "x" * 30 + "NEEDLE" + "y" * 30
        self.assertEqual(compose.match_context(text, 30, 6), "..." + "x" * 20 + "[NEEDLE]" + "y" * 20 + "...")
        self.assertEqual(compose.match_context("abNEEDLEcd", 2, 6), "ab[NEEDLE]cd")

    def test_search_terms(self):  # searchTerms
        text = "Hello hello HELLO world"
        found = compose.search_terms(text, "hello\nab\n  \nWORLD")
        self.assertEqual([f["term"] for f in found], ["hello", "hello", "hello", "WORLD"])
        self.assertEqual(found[3]["context"], "Hello hello HELLO [world]")
        self.assertEqual(compose.search_terms("", "hello"), [])
        self.assertEqual(compose.search_terms("abc", "zzz"), [])
        many = compose.search_terms("aaa " * 50, "aaa")
        self.assertEqual(len(many), 20)


class LiveTests(unittest.TestCase):
    def test_split_lines(self):  # splitLines
        self.assertEqual(compose.split_lines('{"a":1}\n\n{"b"'), {"lines": ['{"a":1}'], "rest": '{"b"'})
        self.assertEqual(compose.split_lines("x\n"), {"lines": ["x"], "rest": ""})
        self.assertEqual(compose.split_lines(""), {"lines": [], "rest": ""})

    def test_apply_event(self):  # applyEvent
        self.assertEqual(compose.apply_event("ab", {"append": "cd"}), "abcd")
        self.assertEqual(compose.apply_event("ab", {"full": "new"}), "new")
        self.assertEqual(compose.apply_event("ab", {"full": "new", "append": "x"}), "new")
        self.assertEqual(compose.apply_event("ab", {}), "ab")
        self.assertEqual(compose.apply_event("ab", {"append": 5}), "ab")

    def test_parse_event(self):
        self.assertEqual(compose.parse_event('{"type":"done"}'), {"type": "done"})
        self.assertIsNone(compose.parse_event("not json"))
        self.assertIsNone(compose.parse_event("[1]"))


class BlockTests(unittest.TestCase):
    version = {"n": 2, "message": "fix", "code": "c", "sent": "s",
               "changes": [{"type": "added", "text": "a"}, {"type": "removed", "text": "r"},
                           {"type": "skip", "text": "k"}, {"type": "same", "text": "e"}]}

    def test_version_label(self):  # versionLabel
        self.assertEqual(compose.version_label(self.version), msg("block.versionMessage", n=2, message="fix"))
        self.assertEqual(compose.version_label({"n": 1}), "v1")

    def test_view_lines(self):  # viewLines
        self.assertEqual(compose.view_lines(None, "code"), [])
        self.assertEqual(compose.view_lines(self.version, "code"), [{"kind": "", "text": "c"}])
        self.assertEqual(compose.view_lines(self.version, "sent"), [{"kind": "", "text": "s"}])
        lines = compose.view_lines(self.version, "changes")
        self.assertEqual([(l["kind"], l["text"]) for l in lines],
                         [("added", "+ a"), ("removed", "- r"), ("skip", "  ... "), ("", "  e")])
        self.assertEqual(lines[2]["server_text"], "k")
        self.assertEqual(compose.view_lines({"code": "c"}, "changes"), [{"kind": "", "text": "c"}])

    def test_view_text(self):  # viewText
        self.assertEqual(compose.view_text(self.version, "code"), "c")
        self.assertEqual(compose.view_text(self.version, "changes"), "+ a\n- r\n  ... k\n  e")


class TitleTests(unittest.TestCase):
    def test_auto_title_on(self):  # autoTitleOn
        self.assertTrue(compose.auto_title_on(None))
        self.assertTrue(compose.auto_title_on({}))
        self.assertTrue(compose.auto_title_on({"auto_title": True}))
        self.assertFalse(compose.auto_title_on({"auto_title": False}))
