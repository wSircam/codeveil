"""Attaching files or a folder and line segments.

What can be verified on the server side (static files, CSP, a send with
many fragments) and, if `node` is available, the pure functions of
ranges.js.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import unittest

from codeveil.server import LOCALE_FILES, STATIC_FILES, WEB_DIR

from i18n_dicts import node_prelude
from test_server import ServerBase

NEW_FILES = ("ranges.js", "attachments.js")
PAGE_JS = tuple(sorted(n for n in STATIC_FILES if n.endswith(".js")))
SCRIPT_JS = tuple(n for n in PAGE_JS if n not in LOCALE_FILES)


def read_web(name: str) -> str:
    with open(os.path.join(str(WEB_DIR), name), "r", encoding="utf-8") as handle:
        return handle.read()


class TestAttachmentStaticFiles(ServerBase):
    """The new modules are served and the security policy does not change."""

    def test_new_static_files_and_csp(self):
        for name in NEW_FILES:
            status, headers, body = self.get("/static/" + name)
            self.assertEqual(status, 200, name)
            values = {n.lower(): v for n, v in headers}
            self.assertTrue(values["content-type"].startswith("text/javascript"))
            self.assertEqual(values["cache-control"], "no-store")
            self.assertGreater(len(body), 100)
        status, headers, _ = self.page()
        self.assertEqual(status, 200)
        values = {n.lower(): v for n, v in headers}
        self.assertTrue(values["content-security-policy"].startswith("default-src 'self'"))
        status, _, _ = self.get("/static/other.js")
        self.assertEqual(status, 404)

    def test_page_links_modules_and_inputs(self):
        html = read_web("index.html")
        for name in PAGE_JS:
            self.assertIn('src="/static/%s"' % name, html)
        # No inline JS (the CSP would block it).
        for tag in re.findall(r"<script\b[^>]*>", html):
            self.assertIn("src=", tag)
        self.assertRegex(html, r'<input id="att-input-files"[^>]*\bmultiple\b')
        self.assertRegex(html, r'<input id="att-input-folder"[^>]*\bwebkitdirectory\b')
        self.assertIn('<dialog id="dialog-attachments"', html)
        self.assertIn('<dialog id="dialog-rebuild"', html)
        self.assertIn('id="rebuild-risk"', html)
        # Order: the new modules go before app.js, which wires them.
        self.assertLess(html.index("ranges.js"), html.index("app.js"))
        self.assertLess(html.index("attachments.js"), html.index("app.js"))

    def test_js_without_innerhtml_urls_or_server_routes(self):
        for name in SCRIPT_JS:
            text = read_web(name)
            self.assertNotIn("innerHTML", text, name)
            self.assertNotIn("window.confirm", text, name)
            self.assertNotIn("http://", text, name)
            self.assertNotIn("https://", text, name)
        # Attaching reads in the browser and does not talk to the server.
        for name in NEW_FILES:
            text = read_web(name)
            self.assertNotIn("fetch(", text)
            self.assertNotIn("api(", text)
        # What travels is code; neither the path nor the full text leave the browser.
        self.assertNotIn("webkitRelativePath", read_web("preview.js"))
        self.assertNotIn(".full", read_web("preview.js"))
        self.assertNotIn("location", read_web("preview.js"))


class TestSendManyFragments(ServerBase):
    """A send with 30 fragments works within the 5 MB limit."""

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

    def test_1_mb_cap_fits_in_the_maximum_body(self):
        """The page total cap (1 MB) leaves slack under the 5 MB."""
        fragments = self.fragments(30, 30000 // 40, 10)
        # Reasonable worst case: UTF-8 of JSON.stringify with everything on one line.
        cap = 1024 * 1024
        filler = "x" * (cap // 30)
        body = {"message": "m", "provider": None, "model": None,
                "fragments": [dict(f, code=filler) for f in fragments]}
        size = len(json.dumps(body, ensure_ascii=False).encode("utf-8"))
        self.assertLess(size, 2 * cap)
        self.assertLess(size, 5 * 1024 * 1024)

    def test_30_fragments_preview(self):
        chat = self.create_chat(mode="api")
        fragments = self.fragments(30, 20, 10)
        body = {"message": "review", "fragments": fragments,
                "provider": None, "model": None}
        status, _, data = self.post(
            "/api/chats/%s/preview" % chat["id"], body
        )
        self.assertEqual(status, 200)
        preview = json.loads(data)
        self.assertTrue(preview["ok"], preview)
        # Consistent aliases across files: no real name survives.
        for i in (0, 15, 29):
            self.assertNotIn("Class%d" % i, preview["markdown"])
        self.assertNotIn("method3", preview["markdown"])

    def test_body_over_the_cap_still_gives_413(self):
        chat = self.create_chat(mode="api")
        status, _, _ = self.post(
            "/api/chats/%s/preview" % chat["id"],
            raw=b"x" * (5 * 1024 * 1024 + 1),
        )
        self.assertEqual(status, 413)

    def test_segment_travels_without_the_rest_of_the_file(self):
        """The server only sees what arrives in code (the range already applied)."""
        chat = self.create_chat(mode="api")
        fragments = [{
            "filename": "Partial.kt", "label": "",
            "code": "fun segment(): Int = 1\n", "mode": "auto",
        }]
        status, _, data = self.post(
            "/api/chats/%s/preview" % chat["id"],
            {"message": "m", "fragments": fragments,
             "provider": None, "model": None},
        )
        self.assertEqual(status, 200)
        self.assertNotIn("full", json.loads(data)["markdown"])


NODE = shutil.which("node")

NODE_SCRIPT = r"""
const fs = require("fs");
const vm = require("vm");
const ctx = { supportedExtensions: () => [".kt", ".kts"] };
vm.createContext(ctx);
for (const path of process.argv.slice(1)) { vm.runInContext(fs.readFileSync(path, "utf8"), ctx); }
const r = vm.runInContext(`JSON.stringify({
  lines: [countLines(""), countLines("a"), countLines("a\\n"), countLines("a\\nb"), countLines("a\\n\\n")],
  base: [baseName("a/b/C.kt"), baseName("a\\\\b\\\\C.kt"), baseName("C.kt")],
  ext: [isSupportedExtension("X.KT"), isSupportedExtension("X.kts"), isSupportedExtension("X.txt"), isSupportedExtension("Makefile"), isSupportedExtension(".kt")],
  ign: [inIgnoredFolder("p/build/X.kt"), inIgnoredFolder("p/a/.git/X.kt"), inIgnoredFolder("p/a/X.kt"), inIgnoredFolder("build/X.kt"), inIgnoredFolder("p/Pods/X.kt"), inIgnoredFolder("p/DerivedData/a/X.kt"), inIgnoredFolder("")],
  seg: [lineSegment("a\\nb\\nc\\nd\\n", 2, 3), lineSegment("a\\nb", 2, 2), lineSegment("a\\nb", null, null)],
  range: [parseRange("", "", 10), parseRange("1", "10", 10), parseRange("3", "", 10), parseRange("", "4", 10), parseRange("5", "4", 10), parseRange("0", "4", 10), parseRange("1", "11", 10), parseRange("a", "", 10)],
  size: [formatSize(10), formatSize(2048), formatSize(1048576)],
  chip: [chipDetail({code: "a\\nb\\n"}), chipDetail({full: "x", from: 120, to: 160, code: "a\\nb"}), rangeText({full: "x", from: null, to: null})],
  newlines: normalizeNewlines("a\\r\\nb\\rc")
})`, ctx);
process.stdout.write(r);
"""


@unittest.skipUnless(NODE, "node is not installed")
class TestPureFunctions(unittest.TestCase):
    """Pure functions of ranges.js run with node (no DOM), with the
    English dictionary loaded."""

    @classmethod
    def setUpClass(cls):
        path = os.path.join(str(WEB_DIR), "ranges.js")
        output = subprocess.run(
            [NODE, "-e", NODE_SCRIPT] + node_prelude() + [path],
            capture_output=True, text=True, timeout=30, check=True,
        )
        cls.r = json.loads(output.stdout)

    def test_count_lines(self):
        self.assertEqual(self.r["lines"], [0, 1, 1, 2, 2])

    def test_base_name_without_folders(self):
        self.assertEqual(self.r["base"], ["C.kt", "C.kt", "C.kt"])

    def test_extensions(self):
        self.assertEqual(self.r["ext"], [True, True, False, False, False])

    def test_ignored_folders(self):
        self.assertEqual(
            self.r["ign"], [True, True, False, False, True, True, False]
        )

    def test_segment(self):
        self.assertEqual(self.r["seg"], ["b\nc", "b", "a\nb"])

    def test_range(self):
        range_ = self.r["range"]
        self.assertEqual(range_[0], {"from": None, "to": None})
        self.assertEqual(range_[1], {"from": None, "to": None})
        self.assertEqual(range_[2], {"from": 3, "to": 10})
        self.assertEqual(range_[3], {"from": 1, "to": 4})
        for i in range(4, 8):
            self.assertIn("error", range_[i])

    def test_format_and_chip(self):
        self.assertEqual(self.r["size"], ["10 B", "2.0 KB", "1.00 MB"])
        self.assertEqual(
            self.r["chip"], ["2 lines", "120-160 (2 lines)", ""]
        )
        self.assertEqual(self.r["newlines"], "a\nb\nc")


if __name__ == "__main__":
    unittest.main()
