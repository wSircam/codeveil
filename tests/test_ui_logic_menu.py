"""Tests of codeveil.ui_logic.menu (ports of web/panel.js, chats.js,
archived.js, title.js and timeline.js pure parts)."""

import unittest

from codeveil.ui_logic import menu
from codeveil.ui_logic.messages import msg


def chat(id, updated="2026-01-01", status="active", **extra):
    return dict({"id": id, "updated": updated, "status": status, "title": "T" + id}, **extra)


class ViewTests(unittest.TestCase):
    def test_menu_view_for(self):  # menuViewFor
        self.assertEqual(menu.menu_view_for(None, "context"), "list")
        self.assertEqual(menu.menu_view_for({"draft": True}, "context"), "list")
        self.assertEqual(menu.menu_view_for({"id": "a"}, "context"), "context")
        self.assertEqual(menu.menu_view_for({"id": "a"}, "list"), "list")
        self.assertEqual(menu.menu_view_for({"id": "a"}, "weird"), "list")

    def test_archived_and_read_only(self):  # isArchived, showReadOnly
        self.assertTrue(menu.is_archived({"status": "archived"}))
        self.assertFalse(menu.is_archived(None))
        self.assertFalse(menu.is_archived({"status": "active"}))
        self.assertTrue(menu.read_only({"status": "archived"}))

    def test_title_editable(self):  # titleEditable
        self.assertTrue(menu.title_editable({"id": "a", "status": "active"}))
        self.assertFalse(menu.title_editable({"draft": True}))
        self.assertFalse(menu.title_editable({"status": "archived"}))
        self.assertFalse(menu.title_editable(None))

    def test_reasoning_picker_enabled(self):  # paintReasoning
        self.assertTrue(menu.reasoning_picker_enabled({"status": "active"}, True))
        self.assertFalse(menu.reasoning_picker_enabled({"status": "active"}, False))
        self.assertFalse(menu.reasoning_picker_enabled(None, True))
        self.assertFalse(menu.reasoning_picker_enabled({"status": "archived"}, True))

    def test_empty_timeline_key(self):  # emptyTimelineText
        self.assertEqual(menu.empty_timeline_key({"status": "archived"}), "timeline.archivedEmpty")
        self.assertEqual(menu.empty_timeline_key({"draft": True}), "timeline.draftEmpty")
        self.assertEqual(menu.empty_timeline_key({"id": "x"}), "timeline.empty")
        self.assertEqual(menu.empty_timeline_key(None), "timeline.empty")

    def test_chat_review_prefers_unsaved(self):  # chatReview
        saved = {"id": "a", "last_review": "saved"}
        self.assertEqual(menu.chat_review(saved, {"a": "unsaved"}), "unsaved")
        self.assertEqual(menu.chat_review(saved, {}), "saved")
        self.assertIsNone(menu.chat_review({"id": "a"}, {}))
        self.assertIsNone(menu.chat_review(None, {}))


class ListTests(unittest.TestCase):
    def test_active_order_newest_activity_then_id(self):  # byRecentActivity
        chats = [chat("a", "2026-01-01"), chat("c", "2026-01-02"), chat("b", "2026-01-01"),
                 {"id": "z"}]
        self.assertEqual([c["id"] for c in menu.sort_active(chats)], ["c", "b", "a", "z"])

    def test_archived_order_most_recent_first(self):  # byRecentlyArchived
        chats = [chat("a", status="archived", archived_at="2026-01-01"),
                 chat("b", status="archived", archived_at="2026-03-01"),
                 chat("c", status="archived")]
        self.assertEqual([c["id"] for c in menu.sort_archived(chats)], ["b", "a", "c"])

    def test_equal_dates_keep_input_order(self):
        chats = [chat("a", status="archived", archived_at="d"), chat("b", status="archived", archived_at="d")]
        self.assertEqual([c["id"] for c in menu.sort_archived(chats)], ["a", "b"])

    def test_build_chat_list(self):  # renderList, renderArchived
        result = menu.build_chat_list([chat("a"), chat("b", status="archived", archived_at="x")])
        self.assertEqual(([c["id"] for c in result.active], [c["id"] for c in result.archived]),
                         (["a"], ["b"]))
        self.assertIsNone(result.empty_key)
        self.assertEqual(result.archived_summary, msg("archived.summary", count=1))
        self.assertTrue(result.archived_visible)

    def test_empty_notes(self):
        self.assertEqual(menu.build_chat_list([]).empty_key, "chatList.empty")
        self.assertFalse(menu.build_chat_list([]).archived_visible)
        only_archived = menu.build_chat_list([chat("b", status="archived")])
        self.assertEqual(only_archived.empty_key, "chatList.noActive")
        self.assertEqual(menu.build_chat_list(None).empty_key, "chatList.empty")


class DisplayTests(unittest.TestCase):
    def test_display_title(self):  # displayTitle
        self.assertEqual(menu.display_title({"draft": True, "title": "x"}), menu.Title(key="chat.new"))
        self.assertEqual(menu.display_title({"title_auto": True, "title": "New chat"}).key, "chat.new")
        # Also when the automatic title is off or failed: the stored text never reaches the UI.
        self.assertEqual(menu.display_title({"title_auto": False, "title": "New chat"}).key, "chat.new")
        self.assertEqual(menu.display_title({"title_auto": False, "title": "Other"}).text, "Other")
        self.assertEqual(menu.display_title({"title": "Mine"}).text, "Mine")
        self.assertEqual(menu.display_title({"title": "", "id": "abc"}).text, "abc")

    def test_escape_html(self):
        self.assertEqual(menu.escape_html('<b>&"'+"'"+'x'), "&lt;b&gt;&amp;&quot;&#39;x")
        self.assertEqual(menu.escape_html("&amp;"), "&amp;amp;")
        self.assertEqual(menu.escape_html(None), "")
        self.assertEqual(menu.escape_html("plain"), "plain")

    def test_status_text(self):  # statusText
        active = menu.status_text(chat("a", "2026-02-02"))
        self.assertEqual((active.message, active.suffix), (msg("chat.status.active"), " - 2026-02-02"))
        archived = menu.status_text(chat("a", status="archived", archived_at="2026-03-03"))
        self.assertEqual((archived.message, archived.suffix),
                         (msg("chatList.archivedLine", date="2026-03-03"), ""))

    def test_fragment_labels(self):  # renderChatBlocks
        self.assertEqual(menu.fragment_label({"filename_real": "A.kt", "label": "v2"}), "v2/A.kt")
        self.assertEqual(menu.fragment_label({"filename_real": "A.kt", "label": ""}), "A.kt")
        blocks = [{"filename_real": "a"}, {"filename_real": "b", "deleted": True}]
        self.assertEqual(len(menu.context_blocks({"blocks": blocks})), 1)
        self.assertEqual(menu.context_blocks(None), [])


class OptionTests(unittest.TestCase):
    def test_options_per_state(self):  # chatOptions
        active = menu.chat_options(chat("a"))
        self.assertEqual([o.id for o in active], ["edit", "move", "archive", "delete"])
        self.assertEqual(active[2].label, msg("chatList.archive"))
        self.assertEqual([o.danger for o in active], [False, False, False, True])
        archived = menu.chat_options(chat("a", status="archived"))
        self.assertEqual([o.id for o in archived], ["edit", "move", "unarchive", "delete"])
        self.assertEqual(archived[2].label, msg("chat.unarchive"))

    def test_top_bar_menu_has_nothing_for_draft(self):  # chatMenuItems
        self.assertEqual(menu.chat_menu_items({"draft": True}), [])
        self.assertEqual(menu.chat_menu_items(None), [])
        self.assertEqual(len(menu.chat_menu_items(chat("a"))), 4)

    def test_delete_dialog_text(self):  # askDeleteChat
        self.assertEqual(menu.delete_dialog_text({"title": "Mine"}), msg("deleteDialog.text", name="Mine"))
        self.assertEqual(menu.delete_dialog_text({"title": ""}),
                         msg("deleteDialog.text", name=msg("chat.untitled")))


class PanelWidthTests(unittest.TestCase):
    def test_clamp_panel_width(self):  # clampPanelWidth
        self.assertEqual(menu.clamp_panel_width(100, 1600), 300)
        self.assertEqual(menu.clamp_panel_width(500.4, 1600), 500)
        # As wide as the window less the side menu and a tenth for the chat.
        self.assertEqual(menu.clamp_panel_width(5000, 1600), 1440)
        self.assertEqual(menu.clamp_panel_width(5000, 1600, 264), 1176)
        self.assertEqual(menu.clamp_panel_width(1100, 1600, 56), 1100)
        self.assertEqual(menu.clamp_panel_width(5000, 300), 300)  # never below the minimum
        self.assertEqual(menu.clamp_panel_width(500.5, 1600), 501)
