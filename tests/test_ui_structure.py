"""Page structure: top bar, pinned side menu head and foot, compose box
and the reusable popup menu (static checks on index.html, JS and CSS)."""

import os
import re
import unittest

from codeveil.web.server import WEB_DIR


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
        self.assertNotIn("copyPath", items)
        self.assertNotIn("copyStarter", items)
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
        self.assertNotIn('id="workspace-folder"', HTML)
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

    def test_review_is_a_standalone_icon_button_next_to_send(self):
        group = between('<div class="send-group">', '</div>')
        self.assertLess(group.index('id="btn-review"'), group.index('id="btn-send-direct"'))
        self.assertRegex(group, r'<button id="btn-review"[^>]*class="[^"]*review-button')
        self.assertIn('<svg', between('id="btn-review"', 'id="btn-send-direct"'))
        self.assertIn('data-i18n-aria-label="compose.review"', group)
        self.assertIn('data-i18n-title="compose.reviewTitle"', group)
        self.assertIn('aria-keyshortcuts="Control+Enter"', group)
        # No chevron menu or rebuild leftovers.
        for stale in ("btn-send-more", "send-menu", "btn-rebuild", "dialog-rebuild"):
            self.assertNotIn(stale, HTML)
        app = read_web("app.js")
        self.assertIn('$("btn-review").addEventListener("click"', app)
        self.assertNotIn("send-menu", app)
        self.assertNotIn("syncSendMenu", read_web("chats.js") + read_web("preview.js"))

    def test_rebuild_is_gone(self):
        for name in ("rebuild.js",):
            self.assertFalse(os.path.exists(os.path.join(str(WEB_DIR), name)), name)
        self.assertNotIn("rebuild", HTML.lower())

    def test_archived_composer_collapses_with_easing(self):
        self.assertIn('class="composer-collapse"', HTML)
        css = read_web("style.css")
        hidden = css_block(css, ".compose-zone.read-only .composer-collapse")
        for rule in ("grid-template-rows: 0fr", "opacity: 0", "visibility: hidden"):
            self.assertIn(rule, hidden)
        motion = css[css.index("@media (prefers-reduced-motion: no-preference)"):]
        self.assertIn("grid-template-rows var(--muted) var(--ease)", motion)
        self.assertIn("visibility 0s linear var(--muted)", motion)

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


class TestSettingsTypeScale(unittest.TestCase):
    def test_tokens_exist_and_settings_use_them(self):
        css = read_web("style.css")
        for token in ("title", "label", "body"):
            self.assertIn("--type-%s-size:" % token, css)
            self.assertIn("--type-%s-weight:" % token, css)
        self.assertIn("font-size: var(--type-label-size);", css)
        self.assertIn("#dialog-settings .note {", css)


if __name__ == "__main__":
    unittest.main()
