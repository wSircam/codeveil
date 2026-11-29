"""Writing and sending without choosing a chat: the page opens a new draft
chat (no create dialog) and Review/Send work on it. The draft does not
exist on disk until the first send (test_chat_draft.py).
"""

import json
import os
import re
import shutil
import subprocess
import unittest

from codeveil.web.server import WEB_DIR

NODE = shutil.which("node")


def read_web(name):
    with open(os.path.join(str(WEB_DIR), name), encoding="utf-8") as handle:
        return handle.read()


def function_body(js, name):
    start = re.search(r"(async )?function %s\(" % name, js).start()
    end = js.index("\n}\n", start)
    return js[start:end]


class TestStatic(unittest.TestCase):
    def test_review_and_send_ensure_a_chat(self):
        js = read_web("preview.js")
        for name in ("review", "sendDirect"):
            body = function_body(js, name)
            self.assertIn("hasSomethingToSend()", body, name)
            self.assertIn("await ensureChat()", body, name)
            # There is no silent return anymore when the chat is missing.
            self.assertNotIn("if (!state.chat", body, name)

    def test_buttons_active_without_a_chat(self):
        body = function_body(read_web("chats.js"), "updateButtons")
        self.assertIn("(!chat || !isArchived(chat))", body)

    def test_no_create_dialog(self):
        html = read_web("index.html")
        for ident in ('id="form-new"', 'id="new-title"', 'id="new-terms"',
                      'id="btn-create"'):
            self.assertNotIn(ident, html)
        app = read_web("app.js")
        self.assertNotIn("form-new", app)
        new_part = app[app.index('$("btn-new-chat").addEventListener'):]
        self.assertIn("openDraft()", new_part[:new_part.index("});")])

    def test_the_page_opens_a_draft(self):
        app = read_web("app.js")
        startup = app[app.index("loadConfig().then"):]
        self.assertIn("openDraft()", startup[:startup.index("});")])
        # Deleting the open chat leaves a draft, not an empty page.
        self.assertIn("openDraft()", function_body(read_web("chats.js"), "confirmDeleteChat"))

    def test_ensure_chat_creates_nothing(self):
        body = function_body(read_web("chats.js"), "ensureChat")
        self.assertNotIn('api("POST"', body)

    def test_draft_send_sends_the_profile_and_opens_the_created_chat(self):
        js = read_web("preview.js")
        self.assertIn("draftData(state.chat)", function_body(js, "review"))
        self.assertIn("draftData(sentChat)", function_body(js, "send"))
        after = function_body(js, "openAfterSend")
        self.assertIn("data.chat_id", after)
        self.assertIn("followTitle(id)", after)


NODE_SCRIPT = r"""
const fs = require("fs");
const vm = require("vm");
const ctx = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
const r = vm.runInContext(`JSON.stringify([
  draftChat({default_profile: "android", terms_txt: ["Acme", "Bank"]}),
  draftChat({default_profile: "ios"}),
  draftChat(null),
  draftData(draftChat({default_profile: "ios", terms_txt: ["Acme"]})),
  draftData({id: "20261122-101010-abcd", profile: "android", terms: ["x"]}),
  draftData(null)
])`, ctx);
process.stdout.write(r);
"""


@unittest.skipUnless(NODE, "node is not installed")
class TestChatDraft(unittest.TestCase):
    def test_draft_default_profile_and_terms(self):
        output = subprocess.run(
            [NODE, "-e", NODE_SCRIPT, os.path.join(str(WEB_DIR), "chats.js")],
            capture_output=True, text=True, timeout=30, check=True,
        )
        android, ios, empty, data, created, nothing = json.loads(output.stdout)
        self.assertEqual(android["id"], "new")
        self.assertTrue(android["draft"])
        self.assertEqual(android["title"], "New chat")
        self.assertEqual((android["profile"], android["terms"]), ("android", ["Acme", "Bank"]))
        self.assertEqual((android["turns"], android["blocks"], android["status"]),
                         ([], [], "active"))
        self.assertEqual(ios["profile"], "ios")
        self.assertEqual(ios["terms"], [])
        self.assertEqual(empty["profile"], "android")
        self.assertEqual(data, {"profile": "ios", "terms": ["Acme"], "reasoning_effort": None})
        self.assertEqual(created, {})
        self.assertEqual(nothing, {})


if __name__ == "__main__":
    unittest.main()
