"""Page structure: top bar, pinned side menu head and foot, compose box
and the reusable popup menu (static checks on index.html, JS and CSS)."""

import os
import re
import unittest

from codeveil.server import WEB_DIR


def read_web(name):
    with open(os.path.join(str(WEB_DIR), name), encoding="utf-8") as handle:
        return handle.read()


def function_body(js, name):
    start = re.search(r"(async )?function %s\(" % name, js).start()
    end = js.index("\n}\n", start)
    return js[start:end]


def css_block(css, selector):
    start = css.index(selector + " {")
    return css[start:css.index("}", start)]


HTML = read_web("index.html")


def between(start, end):
    first = HTML.index(start)
    return HTML[first:HTML.index(end, first)]


class TestTopBar(unittest.TestCase):
    def test_menu_button_first_then_the_title(self):
        bar = between('<header class="topbar">', "</header>")
        self.assertLess(bar.index('id="btn-menu"'), bar.index('id="chat-title"'))
        self.assertIn('data-i18n-aria-label="topbar.menuLabel"', bar)
        for ident in ("btn-chat-title", "chat-title-input", "chat-profile", "btn-panel", "chat-menu"):
            self.assertIn('id="%s"' % ident, bar)
        self.assertLess(bar.index('id="btn-panel"'), bar.index('id="chat-menu"'))
        # Global options are not in the bar.
        self.assertNotIn('id="btn-settings"', bar)

    def test_title_single_line_with_ellipsis(self):
        block = css_block(read_web("style.css"), "#chat-title")
        for text in ("white-space: nowrap", "text-overflow: ellipsis", "overflow: hidden"):
            self.assertIn(text, block)

    def test_title_edit_in_place(self):
        title = read_web("title.js")
        init = function_body(title, "initTitleEdit")
        for text in ('"Enter"', '"Escape"', "finishTitleEdit(true, true)",
                     "finishTitleEdit(false, true)", '"blur"'):
            self.assertIn(text, init)
        editable = function_body(title, "titleEditable")
        self.assertIn("chat.draft", editable)
        self.assertIn("isArchived(chat)", editable)
        finish = function_body(title, "finishTitleEdit")
        # Same endpoint as the edit dialog, keeping the goal.
        self.assertIn('"/edit"', finish)
        self.assertIn("goal: edit.goal", finish)

    def test_chat_menu_only_chat_options(self):
        chats = read_web("chats.js")
        items = function_body(chats, "chatMenuItems")
        self.assertIn("chatOptions(chat)", items)
        self.assertIn('"chat.copyPath"', items)
        self.assertIn('"chat.copyStarter"', items)
        self.assertIn('$("btn-chat-menu").disabled = draft', function_body(chats, "paintHeader"))
        self.assertIn("buildChatMenu()", read_web("app.js"))
        self.assertIn("buildChatMenu()", function_body(read_web("app.js"), "relabelPage"))
        # The copy buttons of the old header are gone.
        self.assertNotIn('id="btn-copy-path"', HTML)
        self.assertNotIn('id="btn-copy-starter"', HTML)


class TestSideMenu(unittest.TestCase):
    def test_head_pinned_and_only_the_list_scrolls(self):
        listing = between('id="list-view"', "</nav>")
        head = listing[listing.index('class="menu-head"'):listing.index('class="menu-scroll"')]
        self.assertIn('id="btn-new-chat"', head)
        scroll = listing[listing.index('class="menu-scroll"'):]
        for ident in ("chat-list", "archived-section"):
            self.assertIn('id="%s"' % ident, scroll)
        css = read_web("style.css")
        self.assertIn("overflow: hidden", css_block(css, ".zone-chats"))
        self.assertIn("overflow-y: auto", css_block(css, ".menu-scroll,\n.context-view"))
        self.assertIn("flex: none", css_block(css, ".menu-head"))
        self.assertIn("flex: none", css_block(css, ".menu-foot"))

    def test_settings_pinned_at_the_bottom(self):
        menu = between('id="side-menu"', "</aside>")
        foot = menu[menu.index('class="menu-foot"'):]
        self.assertIn('id="btn-settings"', foot)
        self.assertIn('id="workspace-folder"', foot)
        # After both views: visible from the list and from the context.
        self.assertGreater(menu.index('class="menu-foot"'), menu.index('id="context-view"'))


class TestComposer(unittest.TestCase):
    def test_one_box_with_chips_message_and_toolbar(self):
        box = between('<div class="composer">', '<p id="startup-announce"')
        order = [box.index('id="%s"' % ident) for ident in
                 ("fragments-container", "message", "attach-menu", "model-selector",
                  "btn-tokens", "btn-send-direct")]
        self.assertEqual(order, sorted(order))
        self.assertIn('class="composer-toolbar"', box)

    def test_secondary_actions_in_the_send_menu(self):
        menu = between('id="send-menu"', 'id="btn-send-direct"')
        for ident in ("btn-send-more", "send-menu-list", "btn-review", "btn-rebuild"):
            self.assertIn('id="%s"' % ident, menu)
        self.assertRegex(menu, r'<button id="btn-review"[^>]*role="menuitem"')
        self.assertRegex(menu, r'<button id="btn-rebuild"[^>]*role="menuitem"')
        self.assertIn('aria-keyshortcuts="Control+Enter"', menu)
        self.assertIn('bindMenu($("send-menu"), $("btn-send-more"), $("send-menu-list"), null)',
                      read_web("app.js"))
        self.assertIn("syncSendMenu()", function_body(read_web("chats.js"), "updateButtons"))
        self.assertIn("syncSendMenu()", function_body(read_web("preview.js"), "markSending"))

    def test_send_is_a_primary_round_button(self):
        self.assertRegex(HTML, r'<button id="btn-send-direct"[^>]*class="primary send-button"')
        self.assertIn("border-radius: 50%", css_block(read_web("style.css"), ".send-button"))

    def test_attach_menu_opens_upwards(self):
        js = read_web("attachments.js")
        self.assertIn('id: "btn-add-attachment"', js)
        self.assertIn("menu-up menu-start", js)


class TestPopupMenu(unittest.TestCase):
    def test_generic_items(self):
        menu = read_web("menu.js")
        fill = function_body(menu, "fillMenu")
        for text in ("option.labelKey", "t(option.labelKey)", "option.disabled",
                     "option.hidden", "option.handler", 'typeof menu.items === "function"'):
            self.assertIn(text, menu if text.startswith("typeof") else fill)
        bind = function_body(menu, "bindMenu")
        for text in ('"aria-haspopup", "menu"', '"aria-expanded", "false"', '"role", "menu"'):
            self.assertIn(text, bind)

    def test_keyboard_skips_disabled_and_esc_closes(self):
        menu = read_web("menu.js")
        self.assertIn("!item.disabled", function_body(menu, "menuItems"))
        key = function_body(menu, "menuKey")
        self.assertIn('"Escape"', key)
        self.assertIn("closeActionMenu(true)", key)


if __name__ == "__main__":
    unittest.main()
