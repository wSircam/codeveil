"""Tests of codeveil.ui_logic.failed_send (Retry / Edit of a failed send)."""

import unittest

from codeveil.ui_logic import compose, failed_send


class SentTextTests(unittest.TestCase):
    def test_has_sent_text(self):
        self.assertTrue(failed_send.has_sent_text("hello", "hello"))
        self.assertTrue(failed_send.has_sent_text("hello\n\nmore", "hello"))
        self.assertTrue(failed_send.has_sent_text("anything", ""))
        self.assertFalse(failed_send.has_sent_text("", "hello"))
        self.assertFalse(failed_send.has_sent_text("hello world", "hello"))
        self.assertFalse(failed_send.has_sent_text("other", "hello"))

    def test_strip_is_the_inverse_of_restored_text(self):
        for current in ("", "  ", "typed meanwhile"):
            restored = compose.restored_text(current, "sent")
            expected = current if current.strip() else ""
            self.assertEqual(failed_send.strip_sent_text(restored, "sent"), expected)

    def test_strip_leaves_unrelated_text(self):
        self.assertEqual(failed_send.strip_sent_text("other", "sent"), "other")
        self.assertEqual(failed_send.strip_sent_text("sent more", "sent"), "sent more")
        self.assertEqual(failed_send.strip_sent_text("abc", ""), "abc")
        self.assertEqual(failed_send.strip_sent_text(None, "sent"), "")


class ItemsTests(unittest.TestCase):
    def test_identity_not_equality(self):
        a, b, twin = {"x": 1}, {"x": 2}, {"x": 1}
        self.assertEqual(failed_send.without_items([a, b, twin], [a]), [b, twin])
        self.assertEqual(failed_send.missing_items([twin], [a, b]), [a, b])
        self.assertEqual(failed_send.missing_items([a, b], [a, b]), [])
        self.assertEqual(failed_send.missing_items([a], None), [])


class ResendSnapshotTests(unittest.TestCase):
    def test_resend_snapshot_drops_the_state_of_the_old_try(self):
        fragment = {"filename": "A.kt", "code": "x"}
        record = {"snapshot": {"key": "chat:1", "message": "hi", "fragments": [fragment],
                               "provider": "p", "model": "m", "cleared": True,
                               "snippets_backup": [object()], "force": True,
                               "reviewed_errors": ["leak: URL in the output"]}}
        snapshot = failed_send.resend_snapshot(record)
        self.assertNotIn("cleared", snapshot)
        self.assertNotIn("snippets_backup", snapshot)
        # A retry is never forced: the accepted review is not carried over.
        self.assertNotIn("force", snapshot)
        self.assertNotIn("reviewed_errors", snapshot)
        self.assertEqual((snapshot["message"], snapshot["provider"], snapshot["model"]),
                         ("hi", "p", "m"))
        self.assertEqual(snapshot["fragments"], [fragment])
        self.assertIsNot(snapshot["fragments"][0], fragment)
        self.assertIn("cleared", record["snapshot"])


if __name__ == "__main__":
    unittest.main()
