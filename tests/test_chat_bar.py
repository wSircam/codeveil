"""Side menu per chat: list view (navigation) or context of the open chat."""

import json
import os
import re
import shutil
import subprocess
import unittest

from codeveil.server import WEB_DIR

NODE = shutil.which("node")


def read_web(name):
    with open(os.path.join(str(WEB_DIR), name), encoding="utf-8") as handle:
        return handle.read()


def function_body(js, name):
    start = re.search(r"(async )?function %s\(" % name, js).start()
    end = js.index("\n}\n", start)
    return js[start:end]


def list_view(html):
    return html[html.index('id="list-view"'):html.index("</nav>")]


def context_view(html):
    start = html.index('id="context-view"')
    return html[start:html.index("</section>", start)]


# Minimal DOM in node: only what the view functions of panel.js touch.
NODE_SCRIPT = r"""
const fs = require("fs");
const vm = require("vm");
function node(id) {
  const classes = new Set();
  return {
    id, hidden: false, textContent: "", dataset: {}, open: false, offsetWidth: 0,
    classList: {
      add: (...c) => c.forEach((x) => classes.add(x)),
      remove: (...c) => c.forEach((x) => classes.delete(x)),
      contains: (c) => classes.has(c), toggle: () => {},
    },
    contains: () => false,
    focus() { ctx.focused = id; },
  };
}
const nodes = {};
const ctx = {
  focused: null,
  state: { chat: null, menuView: "list" },
  $: (id) => (nodes[id] = nodes[id] || node(id)),
  isArchived: (c) => !!c && c.status === "archived",
  profileName: (p) => p,
  displayTitle: (c) => c.title || c.id,
  document: {
    body: node("body"),
    querySelector: () => null,
  },
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
const r = vm.runInContext(`(function () {
  var shots = [];
  function shot(label) {
    shots.push({ label: label, view: state.menuView,
      list: !$("list-view").hidden, context: !$("context-view").hidden,
      title: $("context-title").textContent, archived: !$("context-archived").hidden,
      focus: focused });
  }
  var pure = [
    menuViewFor(null, "context"),
    menuViewFor({ id: "new", draft: true }, "context"),
    menuViewFor({ id: "a1" }, "context"),
    menuViewFor({ id: "a1" }, "list"),
    menuViewFor({ id: "a1" }, undefined),
  ];
  showMenuView("list"); shot("start");
  state.chat = { id: "new", draft: true, title: "New chat" };
  showMenuView("context", { focus: true }); shot("draft");
  state.chat = { id: "a1", title: "Payments", profile: "android", status: "active" };
  showMenuView("context", { focus: true }); shot("enter");
  showMenuView("list", { focus: true }); shot("back");
  state.chat = { id: "a2", title: "Old", profile: "ios", status: "archived" };
  focused = null;
  document.body.classList.add("menu-hidden");
  showMenuView("context", { focus: true }); shot("narrow");
  return { pure: pure, shots: shots };
})()`, ctx);
console.log(JSON.stringify(r));
"""


class TestStructure(unittest.TestCase):
    def test_two_views_in_the_menu(self):
        html = read_web("index.html")
        menu = html[html.index('id="side-menu"'):html.index("</aside>")]
        self.assertIn('<nav id="list-view"', menu)
        self.assertRegex(menu, r'<section id="context-view"[^>]*aria-labelledby="context-title"[^>]*hidden')
        self.assertLess(menu.index("list-view"), menu.index("context-view"))

    def test_list_without_chat_sections(self):
        listing = list_view(read_web("index.html"))
        for ident in ("btn-new-chat", "chat-list", "archived-section", "archived-list"):
            self.assertIn('id="%s"' % ident, listing)
        for ident in ("requests", "new-pending", "block-list", "btn-back-to-chats",
                      "context-title"):
            self.assertNotIn('id="%s"' % ident, listing)

    def test_context_without_list_or_tokens(self):
        context = context_view(read_web("index.html"))
        for ident in ("btn-back-to-chats", "context-title", "context-profile",
                      "context-archived", "requests", "new-pending", "block-list"):
            self.assertIn('id="%s"' % ident, context)
        for ident in ("btn-new-chat", "chat-list", "archived-section", "btn-tokens",
                      "tokens-popover"):
            self.assertNotIn('id="%s"' % ident, context)
        # The back button comes first and is clear.
        self.assertLess(context.index('id="btn-back-to-chats"'), context.index('id="context-title"'))
        self.assertIn('data-i18n="context.back"', context)
        self.assertIn('data-i18n-aria-label="context.backLabel"', context)
        # Context sections open by default.
        for ident in ("sec-questions", "sec-new", "sec-fragments"):
            self.assertRegex(context, r'<details id="%s"[^>]*\bopen\b' % ident)

    def test_no_shortcut_to_switch_chat(self):
        html = read_web("index.html")
        menu = html[html.index('id="side-menu"'):html.index("</aside>")]
        self.assertNotIn("aria-keyshortcuts", menu)
        self.assertNotIn('type="search"', menu)


class TestWiring(unittest.TestCase):
    def test_click_on_the_list_enters_the_context(self):
        chats = read_web("chats.js")
        self.assertIn("enterChat(summary.id)", function_body(chats, "chatItem"))
        enter = function_body(read_web("panel.js"), "enterChat")
        self.assertIn('showMenuView("context", { focus: true })', enter)

    def test_painting_the_chat_keeps_the_view(self):
        body = function_body(read_web("chats.js"), "paintChat")
        self.assertIn("showMenuView(state.menuView)", body)

    def test_created_draft_moves_to_its_context_without_moving_focus(self):
        after = function_body(read_web("preview.js"), "openAfterSend")
        self.assertIn('showMenuView("context")', after)
        self.assertNotIn("focus: true", after)
        # Before using the title (which also rewrites the context one).
        self.assertLess(after.index("showMenuView"), after.index("premiereTitle"))

    def test_automatic_title_reaches_the_context(self):
        title = read_web("title.js")
        self.assertIn('typeTitle($("context-title"), title)',
                      function_body(title, "showTitle"))
        self.assertIn('$("context-title")', function_body(title, "premiereTitle"))
        # paintContext does not overwrite the typewriter.
        self.assertIn("dataset.typing", function_body(read_web("panel.js"), "paintContext"))

    def test_back_and_startup(self):
        panel = read_web("panel.js")
        init = function_body(panel, "initMenuViews")
        self.assertIn('$("btn-back-to-chats").addEventListener("click"', init)
        self.assertIn('showMenuView("list", { focus: true })', init)
        self.assertIn("initMenuViews()", read_web("app.js"))

    def test_storage_with_try(self):
        panel = read_web("panel.js")
        for name in ("readCollapsed", "saveCollapsed"):
            body = function_body(panel, name)
            self.assertIn("localStorage", body)
            self.assertLess(body.index("try {"), body.index("localStorage"))

    def test_animation_only_without_reduced_motion(self):
        css = read_web("style.css")
        motion = css[css.index("@media (prefers-reduced-motion: no-preference)"):]
        for text in (".view-enter-forward", ".view-enter-back",
                     "@keyframes view-forward", "@keyframes view-back"):
            self.assertIn(text, motion)
            self.assertNotIn(text, css[:css.index("@media (prefers-reduced-motion: no-preference)")])

    def test_short_functions(self):
        panel = read_web("panel.js")
        for name in ("menuViewFor", "showMenuView", "animateView", "paintContext",
                     "focusOpenItem", "enterChat", "initMenuViews"):
            self.assertLess(function_body(panel, name).count("\n"), 60, name)


class TestNodeViews(unittest.TestCase):
    @unittest.skipUnless(NODE, "node is not installed")
    def test_view_switch(self):
        output = subprocess.run(
            [NODE, "-e", NODE_SCRIPT, os.path.join(str(WEB_DIR), "panel.js")],
            capture_output=True, check=True,
        ).stdout.decode("utf-8")
        data = json.loads(output)
        self.assertEqual(data["pure"], ["list", "list", "context", "list", "list"])
        shots = {shot.pop("label"): shot for shot in data["shots"]}
        self.assertEqual([shots["start"][k] for k in ("view", "list", "context", "focus")],
                         ["list", True, False, None])
        # The draft has no context: the list stays and focus does not move.
        self.assertEqual(shots["draft"]["view"], "list")
        self.assertIsNone(shots["draft"]["focus"])
        # Entering a chat: only the context, with its title and focus on "<- Chats".
        self.assertEqual(shots["enter"], {"view": "context", "list": False, "context": True,
                                          "title": "Payments", "archived": False,
                                          "focus": "btn-back-to-chats"})
        # Back: only the list; without an item in the fake DOM focus falls on "New chat".
        self.assertEqual(shots["back"]["view"], "list")
        self.assertTrue(shots["back"]["list"])
        self.assertFalse(shots["back"]["context"])
        self.assertEqual(shots["back"]["focus"], "btn-new-chat")
        # Archived with the menu hidden (narrow): read-only context, no focus.
        self.assertEqual(shots["narrow"]["view"], "context")
        self.assertTrue(shots["narrow"]["archived"])
        self.assertIsNone(shots["narrow"]["focus"])


if __name__ == "__main__":
    unittest.main()
