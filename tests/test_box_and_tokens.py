"""Tokens icon next to the model and send box that is emptied on send."""

import json
import os
import re
import shutil
import subprocess
import unittest

from codeveil.server import WEB_DIR

from i18n_dicts import node_prelude

NODE = shutil.which("node")


def read_web(name):
    with open(os.path.join(str(WEB_DIR), name), encoding="utf-8") as handle:
        return handle.read()


def function_body(js, name):
    start = re.search(r"(async )?function %s\(" % name, js).start()
    end = js.index("\n}\n", start)
    return js[start:end]


NODE_SCRIPT = r"""
const fs = require("fs");
const vm = require("vm");
const ctx = {};
vm.createContext(ctx);
for (const path of process.argv.slice(1)) { vm.runInContext(fs.readFileSync(path, "utf8"), ctx); }
console.log(vm.runInContext(`JSON.stringify({
  compact: [0, 950, 1000, 5400, 9960, 40120, 999999, 1200000].map(compactTokens),
  summary: [tokensSummary({input: 5400, output: 6900}), tokensSummary(null)],
  text: [tokensText({input: 12480, output: 1203}), tokensText(null)],
  breakdown: tokensBreakdown({turns: [
    {role: "message"}, {role: "response", tokens: {input: 10, output: 2}},
    {role: "message"}, {role: "response"},
    {role: "message"}, {role: "response", tokens: {input: 30, output: 3}},
  ]}),
  restored: [
    restoredText("", "hello"),
    restoredText("  \\n", "hello"),
    restoredText("hello", "hello"),
    restoredText("something else", "hello"),
  ],
})`, ctx));
"""


class TestPure(unittest.TestCase):
    @unittest.skipUnless(NODE, "node is not installed")
    def test_pure_functions(self):
        output = subprocess.run(
            [NODE, "-e", NODE_SCRIPT] + node_prelude() +
            [os.path.join(str(WEB_DIR), "core.js"), os.path.join(str(WEB_DIR), "preview.js")],
            capture_output=True, check=True,
        ).stdout.decode("utf-8")
        data = json.loads(output)
        self.assertEqual(data["compact"],
                         ["0", "950", "1k", "5.4k", "10k", "40k", "1M", "1.2M"])
        self.assertEqual(data["summary"], ["5.4k / 6.9k", ""])
        self.assertEqual(data["text"], ["input 12.480 \u00b7 output 1.203", ""])
        self.assertEqual(data["breakdown"], [
            {"number": 1, "tokens": {"input": 10, "output": 2}},
            {"number": 2, "tokens": None},
            {"number": 3, "tokens": {"input": 30, "output": 3}},
        ])
        self.assertEqual(data["restored"], ["hello", "hello", "hello", "hello\n\nsomething else"])


class TestTokensStatic(unittest.TestCase):
    def test_accessible_button_next_to_the_selector(self):
        html = read_web("index.html")
        row = html[html.index('class="composer-toolbar"'):]
        row = row[:row.index('id="tokens-popover"')]
        self.assertIn('id="model-selector"', row)
        self.assertIn('id="btn-tokens"', row)
        self.assertIn('data-i18n-aria-label="tokens.title"', row)
        self.assertIn('aria-expanded="false"', row)
        self.assertIn('role="dialog"', html)

    def test_esc_click_outside_and_focus(self):
        js = read_web("chats.js")
        self.assertIn('event.key === "Escape"', js)
        self.assertIn("closeTokens(true)", js)
        self.assertIn("$(\"btn-tokens\").focus()", js)
        self.assertIn("contains(event.target)", js)
        self.assertIn("initTokens();", read_web("app.js"))

    def test_without_chat_it_is_disabled(self):
        body = function_body(read_web("chats.js"), "updateTokens")
        self.assertIn("button.disabled = !total", body)
        self.assertIn('t("tokens.noData")', body)

    def test_popover_conversation_level_only(self):
        js = read_web("chats.js")
        body = function_body(js, "renderTokens")
        for key in ("tokens.input", "tokens.output", "tokens.total", "tokens.partialNote"):
            self.assertIn('t("%s"' % key, body)
        self.assertNotIn("perResponse", body)
        css = read_web("style.css")
        for name in ("tokens-list", "tokens-turn-row", "tokens-bar", "tokens-caption", "tokens-figures"):
            self.assertNotIn(name, css)
            self.assertNotIn(name, js)
        # No token figure per message in the timeline.
        self.assertNotIn("tokensText(turn.tokens", read_web("preview.js"))
        self.assertNotIn("tokensText(turn.tokens", read_web("timeline.js"))

    def test_fields_not_resizable(self):
        css = read_web("style.css")
        self.assertNotIn("resize: vertical", css)
        self.assertRegex(css, r"(?m)^textarea \{[^}]*resize: none;")
        self.assertIn("resize: none;", css[css.index("#message {"):])

    def test_goal_only_in_edit(self):
        html = read_web("index.html")
        self.assertNotIn("new-goal", html)
        self.assertNotIn("new-goal", read_web("app.js"))
        self.assertIn('id="edit-goal"', html)
        self.assertIn('data-i18n="editDialog.goal"', html)


class TestSendStatic(unittest.TestCase):
    def test_send_empties_the_box_after_showing_the_message(self):
        body = function_body(read_web("preview.js"), "send")
        self.assertLess(body.index("showPending("), body.index("clearComposeBox()"))
        self.assertLess(body.index("clearComposeBox()"), body.index("await api("))
        # On success the box is no longer touched (it could erase new text).
        self.assertNotIn('$("message").value = ""', body)

    def test_review_does_not_empty(self):
        js = read_web("preview.js")
        self.assertNotIn("clearComposeBox", function_body(js, "review"))
        self.assertNotIn("clearComposeBox", function_body(js, "sendDirect"))

    def test_failures_return_the_send_to_the_box(self):
        js = read_web("preview.js")
        self.assertIn("failPending(message, retry, restoreSend)", js)
        self.assertIn("failPending(leaks, null, restoreSend)", js)
        send = function_body(js, "send")
        for branch in ("showConflicts(data.conflicts)", "openRebuildDialog(data)"):
            before = send[:send.index(branch)]
            self.assertTrue(before.rstrip().endswith("restoreSend();"), branch)
        self.assertIn("onEdit()", read_web("timeline.js"))


if __name__ == "__main__":
    unittest.main()
