"""Markdown parser of the page (web/markdown.js), run with node.

The pure function parseMarkdown returns a tree (JSON), never HTML.
The tests are skipped if node is not installed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest

from codeveil.web.server import STATIC_FILES, WEB_DIR

NODE = shutil.which("node")

NODE_SCRIPT = r"""
const fs = require("fs");
const vm = require("vm");
const ctx = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
const cases = JSON.parse(fs.readFileSync(0, "utf8"));
ctx.cases = cases;
process.stdout.write(vm.runInContext("JSON.stringify(cases.map(parseMarkdown))", ctx));
"""


def text_node(v):
    return {"t": "text", "v": v}


def paragraph(*c):
    return {"t": "p", "c": list(c)}


BR = {"t": "br"}


class TestMarkdownStatic(unittest.TestCase):
    def test_served_and_without_html(self):
        self.assertIn("markdown.js", STATIC_FILES)
        with open(os.path.join(str(WEB_DIR), "markdown.js"), encoding="utf-8") as h:
            code = h.read()
        self.assertNotIn("innerHTML", code)
        self.assertNotIn("outerHTML", code)
        self.assertNotIn("insertAdjacentHTML", code)
        self.assertNotIn("document.write", code)


@unittest.skipUnless(NODE, "node is not installed")
class TestMarkdownParser(unittest.TestCase):
    """parseMarkdown with typical inputs of a response."""

    def parse(self, *cases):
        path = os.path.join(str(WEB_DIR), "markdown.js")
        output = subprocess.run(
            [NODE, "-e", NODE_SCRIPT, path], input=json.dumps(list(cases)),
            capture_output=True, text=True, timeout=30, check=True,
        )
        return json.loads(output.stdout)

    def one(self, case):
        return self.parse(case)[0]

    def test_paragraphs_and_breaks(self):
        self.assertEqual(self.one("hello\nworld\n\nother"), [
            paragraph(text_node("hello"), BR, text_node("world")),
            paragraph(text_node("other")),
        ])
        self.assertEqual(self.parse("", "\n\n"), [[], []])

    def test_headings(self):
        self.assertEqual(self.one("# One\n## Two ##\n### Three\n#### Four\n#none"), [
            {"t": "h", "level": 1, "c": [text_node("One")]},
            {"t": "h", "level": 2, "c": [text_node("Two")]},
            {"t": "h", "level": 3, "c": [text_node("Three")]},
            paragraph(text_node("#### Four"), BR, text_node("#none")),
        ])

    def test_lists(self):
        tree = self.one("- a\n- b\n  continues\n* c\n\n3. x\n4) y\n- z")
        self.assertEqual(tree, [
            {"t": "ul", "items": [[text_node("a")], [text_node("b"), BR, text_node("continues")], [text_node("c")]]},
            {"t": "ol", "start": 3, "items": [[text_node("x")], [text_node("y")]]},
            {"t": "ul", "items": [[text_node("z")]]},
        ])

    def test_list_after_paragraph_and_paragraph_after_list(self):
        self.assertEqual(self.one("Steps:\n1. one\nend"), [
            paragraph(text_node("Steps:")),
            {"t": "ol", "start": 1, "items": [[text_node("one")]]},
            paragraph(text_node("end")),
        ])

    def test_inline(self):
        tree = self.one("use `fn(a*b)` and **very *important* today** or *italic*")
        self.assertEqual(tree, [paragraph(
            text_node("use "), {"t": "code", "v": "fn(a*b)"}, text_node(" and "),
            {"t": "strong", "c": [
                text_node("very "), {"t": "em", "c": [text_node("important")]}, text_node(" today"),
            ]},
            text_node(" or "), {"t": "em", "c": [text_node("italic")]},
        )])

    def test_code_with_backticks_and_spaces(self):
        self.assertEqual(self.one("`` a`b ``"), [paragraph({"t": "code", "v": "a`b"})])

    def test_unrecognized_stays_plain(self):
        cases = self.parse(
            "2 * 3 * 4", "**unclosed", "`unclosed", "** apart **",
            "<b>html</b> &amp;", "> quote\n---", "a_b_c and __x__",
        )
        self.assertEqual(cases[0], [paragraph(text_node("2 * 3 * 4"))])
        self.assertEqual(cases[1], [paragraph(text_node("**unclosed"))])
        self.assertEqual(cases[2], [paragraph(text_node("`unclosed"))])
        self.assertEqual(cases[3], [paragraph(text_node("** apart **"))])
        self.assertEqual(cases[4], [paragraph(text_node("<b>html</b> &amp;"))])
        self.assertEqual(cases[5], [paragraph(text_node("> quote"), BR, text_node("---"))])
        self.assertEqual(cases[6], [paragraph(text_node("a_b_c and __x__"))])

    def test_crlf_and_elements_in_heading_and_list(self):
        tree = self.one("## Change in `fn1`\r\n- **Cls1**: ready?")
        self.assertEqual(tree, [
            {"t": "h", "level": 2, "c": [text_node("Change in "), {"t": "code", "v": "fn1"}]},
            {"t": "ul", "items": [[{"t": "strong", "c": [text_node("Cls1")]}, text_node(": ready?")]]},
        ])


if __name__ == "__main__":
    unittest.main()
