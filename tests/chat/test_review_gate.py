"""review_gate.py: the first obfuscated sends always go through the Review."""

from __future__ import annotations

import os
import tempfile
import unittest

from codeveil.chat import review_gate


class ReviewGateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name

    def test_locked_until_the_required_sends(self):
        state = review_gate.load(self.home)
        self.assertEqual((state["sends"], state["remaining"], state["always"], state["locked"]),
                         (0, 3, True, True))
        self.assertTrue(review_gate.set_always(self.home, False)["always"])
        for _ in range(3):
            state = review_gate.record_send(self.home)
        self.assertFalse(state["locked"])
        self.assertEqual(state["remaining"], 0)
        self.assertFalse(review_gate.set_always(self.home, False)["always"])
        self.assertFalse(review_gate.load(self.home)["always"])

    def test_broken_file_is_a_fresh_start(self):
        with open(os.path.join(self.home, review_gate.GATE_FILE), "w", encoding="utf-8") as f:
            f.write("{nope")
        self.assertEqual(review_gate.load(self.home)["sends"], 0)

    def test_what_counts(self):
        self.assertFalse(review_gate.obfuscated_something({"fragments": []},
                                                          {"report": {"counts": {}}}))
        self.assertTrue(review_gate.obfuscated_something({"fragments": [{"code": "x"}]}, {}))
        self.assertTrue(review_gate.obfuscated_something({"fragments": []},
                                                         {"report": {"counts": {"Cls": 1}}}))
