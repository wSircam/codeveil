"""Attaching files: a preview with many fragments and line segments.

The pure attachment rules (ranges, extensions, ignored folders, sizes)
are in tests/ui_logic/test_ui_logic_attachments.py.
"""

from __future__ import annotations

import unittest

from service_base import ServiceHome


class TestSendManyFragments(ServiceHome):
    """A preview with 30 fragments keeps consistent aliases across files."""

    def fragments(self, n, methods, unique):
        result = []
        for i in range(n):
            lines = ["class Class%d {" % i]
            for j in range(methods):
                lines.append(
                    "    fun method%d(x: Int): Int = x + %d" % (j % unique, j)
                )
            lines.append("}")
            result.append({
                "filename": "File%d.kt" % i,
                "label": "",
                "code": "\n".join(lines),
                "mode": "auto",
            })
        return result

    def test_30_fragments_preview(self):
        chat = self.create_chat()
        fragments = self.fragments(30, 20, 10)
        body = {"message": "review", "fragments": fragments,
                "provider": None, "model": None}
        preview = self.call(self.service.preview, chat["id"], body)
        self.assertTrue(preview["ok"], preview)
        # Consistent aliases across files: no real name survives.
        for i in (0, 15, 29):
            self.assertNotIn("Class%d" % i, preview["markdown"])
        self.assertNotIn("method3", preview["markdown"])

    def test_segment_travels_without_the_rest_of_the_file(self):
        """The service only sees what arrives in code (the range already applied)."""
        chat = self.create_chat()
        fragments = [{
            "filename": "Partial.kt", "label": "",
            "code": "fun segment(): Int = 1\n", "mode": "auto",
        }]
        preview = self.call(self.service.preview, chat["id"],
                            {"message": "m", "fragments": fragments,
                             "provider": None, "model": None})
        self.assertNotIn("full", preview["markdown"])


if __name__ == "__main__":
    unittest.main()
