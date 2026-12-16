"""Per-chat review: saved in the turn and exposed by the chat view."""

import json
import unittest

from codeveil.chat.api import MAX_REVIEW_ITEMS, _saved_review
from codeveil.core.textproc import Report
from codeveil.chat.views import chat_view

from test_api import BaseApi

class TestSavedReview(BaseApi):
    def test_the_send_saves_the_review_and_the_view_exposes_it(self):
        self.assertIsNone(chat_view(self.chat)["last_review"])
        result = self.send(self.provider())
        self.assertTrue(result.ok, result.error)
        review = chat_view(self.chat)["last_review"]
        self.assertEqual(review["strings_total"], result.report.strings_total)
        self.assertEqual(sorted(review), sorted(
            ["kept", "strings_total", "strings_interpolated", "new_in_prompt",
             "plain_words_matching", "declared_but_kept", "errors", "warnings", "counts"]))
        saved = json.loads(self.chat_json())["turns"][0]["meta"]["review"]
        self.assertEqual(saved, review)
        self.send(self.provider(), "once more", [])
        self.assertEqual(chat_view(self.chat)["last_review"]["strings_total"], 0)

    def test_capped_lists(self):
        report = Report()
        report.warnings = ["w%d" % n for n in range(MAX_REVIEW_ITEMS + 50)]
        report.kept = {"x": ["k%d" % n for n in range(MAX_REVIEW_ITEMS + 5)]}
        view = _saved_review(report)
        self.assertEqual(len(view["warnings"]), MAX_REVIEW_ITEMS)
        self.assertEqual(len(view["kept"]["x"]), MAX_REVIEW_ITEMS)


if __name__ == "__main__":
    unittest.main()
