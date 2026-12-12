"""Tests of codeveil.ui_logic.tokens (ports of web/core.js and chats.js)."""

import unittest

from codeveil.ui_logic import tokens
from codeveil.ui_logic.messages import msg


class FormatTests(unittest.TestCase):
    def test_format_thousands(self):  # formatThousands
        cases = [(0, "0"), (999, "999"), (1000, "1.000"), (12480, "12.480"),
                 (1234567, "1.234.567"), (-5, "0"), (None, "0"), ("abc", "0"),
                 (1500.9, "1.500"), ("2000", "2.000"), (float("nan"), "0")]
        for value, expected in cases:
            self.assertEqual(tokens.format_thousands(value), expected, value)

    def test_compact_tokens(self):  # compactTokens
        cases = [(0, "0"), (950, "950"), (999, "999"), (1000, "1k"), (5400, "5.4k"),
                 (5450, "5.5k"), (9999, "10k"), (10000, "10k"), (40000, "40k"),
                 (40499, "40k"), (40500, "41k"), (999499, "999k"), (999500, "1M"),
                 (1000000, "1M"), (1200000, "1.2M"), (None, "0"), (-3, "0")]
        for value, expected in cases:
            self.assertEqual(tokens.compact_tokens(value), expected, value)

    def test_summary(self):  # tokensSummary
        self.assertEqual(tokens.tokens_summary(None), "")
        self.assertEqual(tokens.tokens_summary({"input": 5400, "output": 950}), "5.4k / 950")

    def test_inline(self):  # tokensText
        self.assertIsNone(tokens.tokens_inline(None))
        self.assertEqual(tokens.tokens_inline({"input": 12480, "output": 1203}),
                         msg("tokens.inline", input="12.480", output="1.203"))


class BreakdownTests(unittest.TestCase):
    def test_breakdown_numbers_only_responses(self):  # tokensBreakdown
        chat = {"turns": [{"role": "human"}, {"role": "response", "tokens": {"input": 1}},
                          {"role": "human"}, {"role": "response"}]}
        self.assertEqual(tokens.tokens_breakdown(chat), [
            {"number": 1, "tokens": {"input": 1}}, {"number": 2, "tokens": None}])
        self.assertEqual(tokens.tokens_breakdown(None), [])

    def test_button_without_data(self):  # updateTokens
        state = tokens.tokens_button({"tokens": None})
        self.assertFalse(state["enabled"])
        self.assertEqual(state["title"], msg("tokens.noData"))
        self.assertEqual(state["summary"], "")

    def test_button_with_partial(self):  # updateTokens
        chat = {"tokens": {"input": 2000, "output": 100, "partial": True}}
        state = tokens.tokens_button(chat)
        self.assertTrue(state["enabled"])
        self.assertEqual(state["summary"], "2k / 100")
        self.assertEqual(state["title"].key, "tokens.chatTitle")
        self.assertEqual(state["title"].params["tokens"], tokens.tokens_inline(chat["tokens"]))
        self.assertEqual(state["partial_suffix"], msg("tokens.partialSuffix"))
        self.assertIsNone(tokens.tokens_button({"tokens": {"input": 1, "output": 1}})["partial_suffix"])

    def test_popover(self):  # renderTokens
        self.assertIsNone(tokens.tokens_popover({}))
        chat = {"tokens": {"input": 10000, "output": 2500, "partial": True},
                "turns": [{"role": "response", "tokens": {"input": 1}}, {"role": "response"},
                          {"role": "response", "tokens": None}]}
        data = tokens.tokens_popover(chat)
        self.assertEqual((data["input"], data["output"], data["total"]), ("10.000", "2.500", "12.500"))
        self.assertEqual(data["partial_note"], msg("tokens.partialNote", count=2))
        chat["tokens"]["partial"] = False
        self.assertIsNone(tokens.tokens_popover(chat)["partial_note"])

    def test_popover_shares_feed_the_bars(self):
        data = tokens.tokens_popover({"tokens": {"input": 3000, "output": 1000}})
        self.assertEqual((data["input_share"], data["output_share"]), (0.75, 0.25))
        empty = tokens.tokens_popover({"tokens": {"input": 0, "output": 0}})
        self.assertEqual((empty["input_share"], empty["output_share"]), (0.0, 0.0))

    def test_popover_spent_counts_the_calls_edits_dropped(self):
        self.assertIsNone(tokens.tokens_popover({"tokens": {"input": 1, "output": 1}})["spent"])
        data = tokens.tokens_popover({"tokens": {"input": 1000, "output": 200},
                                      "discarded_tokens": {"input": 500, "output": 50}})
        self.assertEqual(data["spent"], msg("tokens.spentAll", total="1.750",
                                            input="1.500", output="250"))

    def test_msg_as_dict_nests(self):
        nested = tokens.tokens_button({"tokens": {"input": 1, "output": 2}})["title"].as_dict()
        self.assertEqual(nested["params"]["tokens"]["key"], "tokens.inline")


class EstimatedPartsTest(unittest.TestCase):
    def test_parts_are_scaled_to_the_reported_input(self):
        data = {"parts": {"header": 100, "history": 300, "files": 0, "snippets": 0,
                          "message": 100}, "tokens": {"input": 1000, "output": 50}}
        result = tokens.estimated_parts(data)
        self.assertTrue(result["measured"])
        self.assertEqual([r["tokens"] for r in result["rows"]], ["200", "600", "0", "0", "200"])
        self.assertEqual(result["input"], "1.000")

    def test_without_a_report_uses_characters(self):
        result = tokens.estimated_parts({"parts": {"message": 400}, "tokens": None})
        self.assertFalse(result["measured"])
        self.assertEqual(result["rows"][-1]["tokens"], "100")
        self.assertIsNone(tokens.estimated_parts(None))
