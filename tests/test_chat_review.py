"""Per-chat review (saved in the turn), chat-style timeline and the single
"Edit" dialog."""

import json
import os
import unittest

from codeveil.api import MAX_REVIEW_ITEMS, _saved_review
from codeveil.textproc import Report
from codeveil.views import chat_view

from test_api import BaseApi

WEB = os.path.join(os.path.dirname(__file__), "..", "codeveil", "web")


def read_web(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as handle:
        return handle.read()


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


class TestChatPage(unittest.TestCase):
    # These tests read the web files, which keep their old wire names and
    # Spanish texts until the frontend migration.
    def test_a_single_edit(self):
        chats = read_web("chats.js")
        self.assertIn('texto: "Editar"', chats)
        self.assertNotIn("Renombrar", chats)
        self.assertNotIn("Editar objetivo", chats)

    def test_review_per_chat(self):
        panel, preview, core = read_web("panel.js"), read_web("preview.js"), read_web("core.js")
        self.assertNotIn("estado.revision,", panel)
        self.assertNotIn("estado.revision =", preview)
        self.assertIn("revisiones", core)
        self.assertIn("ultima_revision", panel)

    def test_chat_style_timeline(self):
        timeline, css = read_web("linea.js"), read_web("style.css")
        self.assertNotIn("Mensaje del humano", timeline)
        self.assertIn("contexto recreado", timeline)
        self.assertIn(".burbuja", css)
        self.assertGreaterEqual(css.count("--burbuja-fondo:"), 1)


if __name__ == "__main__":
    unittest.main()
