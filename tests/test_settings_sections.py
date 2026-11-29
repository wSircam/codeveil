"""Settings by sections (ARIA tabs) and chat list order.

Dialog structure (index.html, static), pure functions of settings_nav.js,
chats.js and timeline.js run with node (skipped without node).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest
from html.parser import HTMLParser

from codeveil.web.server import STATIC_FILES, WEB_DIR

from i18n_dicts import node_prelude

SECTIONS = ("providers", "network", "chats", "appearance", "privacy")
NODE = shutil.which("node")


def read_web(name: str) -> str:
    with open(os.path.join(str(WEB_DIR), name), "r", encoding="utf-8") as handle:
        return handle.read()


class Elements(HTMLParser):
    """Attributes of each tag, in order, inside dialog-settings."""

    def __init__(self):
        super().__init__()
        self.inside = False
        self.items = []

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag == "dialog":
            self.inside = data.get("id") == "dialog-settings"
        if self.inside:
            self.items.append((tag, data))

    def handle_endtag(self, tag):
        if tag == "dialog":
            self.inside = False


class TestDialogStructure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        parser = Elements()
        parser.feed(read_web("index.html"))
        cls.items = parser.items
        cls.by_id = {d["id"]: (t, d) for t, d in cls.items if "id" in d}

    def test_tab_list(self):
        _, tablist = self.by_id["st-tablist"]
        self.assertEqual(tablist["role"], "tablist")
        self.assertTrue(tablist.get("data-i18n-aria-label"))
        self.assertIn(tablist["aria-orientation"], ("vertical", "horizontal"))

    def test_each_tab_points_to_its_panel(self):
        selected = 0
        for name in SECTIONS:
            _, tab = self.by_id["st-tab-" + name]
            _, panel = self.by_id["st-panel-" + name]
            self.assertEqual(tab["role"], "tab")
            self.assertEqual(tab["type"], "button")
            self.assertEqual(tab["aria-controls"], "st-panel-" + name)
            self.assertEqual(panel["role"], "tabpanel")
            self.assertEqual(panel["aria-labelledby"], "st-tab-" + name)
            self.assertEqual(panel.get("tabindex"), "0")
            active = tab["aria-selected"] == "true"
            selected += active
            # Only the active one enters the tab order and is visible.
            self.assertEqual(tab.get("tabindex") != "-1", active)
            self.assertEqual("hidden" not in panel, active)
        self.assertEqual(selected, 1)

    def test_no_more_tabs_or_panels(self):
        roles = [d.get("role") for _, d in self.items]
        self.assertEqual(roles.count("tab"), len(SECTIONS))
        self.assertEqual(roles.count("tabpanel"), len(SECTIONS))

    def test_each_field_lives_in_its_section(self):
        expected = {
            "st-providers": "providers", "btn-st-add-provider": "providers",
            "st-orphans": "providers", "st-default": "network", "st-timeout": "network",
            "st-archive": "chats", "st-delete": "chats", "st-days-note": "chats",
            "st-theme": "appearance", "st-language": "appearance",
            "st-terms": "privacy", "st-user": "privacy",
        }
        section = None
        found = {}
        for _, data in self.items:
            if data.get("role") == "tabpanel":
                section = data["id"][len("st-panel-"):]
            if data.get("id") in expected:
                found[data["id"]] = section
        self.assertEqual(found, expected)

    def test_footer_and_notices_outside_the_panels(self):
        # No global "Save settings" (each change is saved at its moment):
        # the footer only has "Close" (btn-st-close-foot); see
        # test_settings_cards.py.
        for id_ in ("btn-st-close-foot", "btn-st-close", "st-error",
                    "st-status", "st-discard",
                    "btn-st-keep-editing", "btn-st-discard"):
            self.assertIn(id_, self.by_id)
        self.assertEqual(self.by_id["st-error"][1]["role"], "alert")
        self.assertIn("hidden", self.by_id["st-discard"][1])

    def test_static_files_and_script_order(self):
        self.assertIn("settings_nav.js", STATIC_FILES)
        html = read_web("index.html")
        self.assertIn('src="/static/settings_nav.js"', html)
        self.assertLess(html.index("settings_nav.js"), html.index('/static/settings.js'))
        self.assertLess(html.index('/static/settings.js'), html.index("app.js"))

    def test_no_confirm_or_inner_html_and_animation_with_reduced_motion(self):
        js = read_web("settings_nav.js")
        for forbidden in ("innerHTML", "window.confirm", "confirm("):
            self.assertNotIn(forbidden, js)
        css = read_web("style.css")
        cut = css.index("prefers-reduced-motion: no-preference")
        self.assertNotIn(".st-enter", css[:cut])
        self.assertIn(".st-panel.st-enter", css[cut:])
        settings_js = read_web("settings.js")
        self.assertIn("selectSection", settings_js)
        self.assertIn("showErrorInSection", settings_js)


NODE_SCRIPT = r"""
const fs = require("fs");
const vm = require("vm");
const ctx = {};
vm.createContext(ctx);
for (const path of process.argv.slice(1)) {
  vm.runInContext(fs.readFileSync(path, "utf8"), ctx);
}
const r = vm.runInContext(`JSON.stringify({
  keys: ["ArrowDown", "ArrowRight", "ArrowUp", "ArrowLeft", "Home", "End", "Tab", "a"]
    .map(k => [nextSection(0, 4, k), nextSection(3, 4, k), nextSection(2, 4, k)]),
  errors: [
    {code: "setting_out_of_range", params: {field: "days to archive", min: 1, max: 3650}},
    {code: "setting_not_number", params: {field: "days to delete archived chats"}},
    {code: "setting_not_number", params: {field: "global timeout"}},
    {code: "invalid_default_model"},
    {code: "default_model_not_configured"},
    {code: "setting_invalid_list", params: {field: "sensitive terms"}},
    {code: "setting_invalid_list", params: {field: "personal names"}},
    {code: "invalid_provider_name", params: {provider: "provider fake"}},
    {code: "duplicate_provider_name"},
    {code: "config_malformed"},
    null
  ].map(e => sectionForError(e)),
  order: [
    {id: "a", updated: "2026-01-02T00:00:00"}, {id: "b", updated: "2026-03-01T00:00:00"},
    {id: "c", updated: "2026-01-02T00:00:00"}, {id: "d"}
  ].sort(byRecentActivity).map(c => c.id),
  empty: [emptyTimelineText({status: "archived"}), emptyTimelineText({status: "active"}), emptyTimelineText(null)],
  size: [
    validSettingsSize({width: 1400, height: 900}, 1920, 1080),
    validSettingsSize({width: 300, height: 200}, 1920, 1080),
    validSettingsSize({width: 3000, height: 3000}, 1280, 800),
    validSettingsSize(null, 1920, 1080),
    validSettingsSize({width: "x", height: 600}, 1920, 1080),
    validSettingsSize({width: 800, height: 600}, 500, 800)
  ]
})`, ctx);
process.stdout.write(r);
"""


@unittest.skipUnless(NODE, "node is not installed")
class TestPureFunctions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paths = node_prelude() + [
            os.path.join(str(WEB_DIR), n) for n in ("settings_nav.js", "chats.js", "timeline.js")]
        output = subprocess.run(
            [NODE, "-e", NODE_SCRIPT] + paths,
            capture_output=True, text=True, timeout=30, check=True,
        )
        cls.r = json.loads(output.stdout)

    def test_tab_keys(self):
        self.assertEqual(self.r["keys"], [
            [1, 0, 3], [1, 0, 3], [3, 2, 1], [3, 2, 1],
            [0, 0, 0], [3, 3, 3], [None, None, None], [None, None, None],
        ])

    def test_error_leads_to_its_section(self):
        e = self.r["errors"]
        self.assertEqual(e[0], {"section": "chats", "field": "st-archive"})
        self.assertEqual(e[1], {"section": "chats", "field": "st-delete"})
        self.assertEqual(e[2], {"section": "network", "field": "st-timeout"})
        self.assertEqual(e[3]["section"], "network")
        self.assertEqual(e[4]["section"], "network")
        self.assertEqual(e[5], {"section": "privacy", "field": "st-terms"})
        self.assertEqual(e[6], {"section": "privacy", "field": "st-user"})
        self.assertEqual(e[7], {"section": "providers", "field": None})
        self.assertEqual(e[8], {"section": "providers", "field": None})
        self.assertIsNone(e[9])
        self.assertIsNone(e[10])

    def test_active_by_last_activity(self):
        # Most recent first; with the same date, the larger id; without a date last.
        self.assertEqual(self.r["order"], ["b", "c", "a", "d"])

    def test_empty_chat_text(self):
        archived, active, none = self.r["empty"]
        self.assertEqual(archived, "Archived chat without messages.")
        self.assertIn("Write below", active)
        self.assertIn("Write below", none)

    def test_remembered_size_fits_the_window(self):
        s = self.r["size"]
        self.assertEqual(s[0], {"width": 1400, "height": 900})   # fits: same
        self.assertEqual(s[1], {"width": 520, "height": 420})    # minimum
        self.assertEqual(s[2], {"width": 1264, "height": 784})   # cap: window - 16
        self.assertIsNone(s[3])                                  # nothing saved
        self.assertIsNone(s[4])                                  # broken saved value
        self.assertIsNone(s[5])                                  # narrow window


class TestResizableDialog(unittest.TestCase):
    def test_css_allows_resizing_except_when_narrow(self):
        css = (WEB_DIR / "style.css").read_text(encoding="utf-8")
        block = css[css.index(".dialog-settings {"):]
        block = block[:block.index("}")]
        self.assertIn("resize: both", block)
        self.assertIn("min-width", block)
        self.assertIn(".dialog-settings { resize: none; }", css)


if __name__ == "__main__":
    unittest.main()
