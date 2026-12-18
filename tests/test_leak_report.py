"""Readable leak report: the preview gets each leak with its raw value
(never stored), and the panel points at it with line numbers and a
highlight."""

from __future__ import annotations

import contextlib
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from service_base import FakeProviderService  # noqa: E402

from codeveil.core import textproc  # noqa: E402
from codeveil.core.report import add_finding  # noqa: E402
from codeveil.core.textproc import Report  # noqa: E402
from codeveil.chat.views import report_view  # noqa: E402
from codeveil.ui_logic import compose  # noqa: E402
from codeveil.ui_logic.messages import msg  # noqa: E402


def raw_network():
    """Keep network values in the prose as typed (where markers replace
    them), so they reach the leak scan."""
    if hasattr(textproc, "_apply_network"):
        return mock.patch.object(textproc, "_apply_network", lambda text, mapping: text)
    return contextlib.nullcontext()


class TestReportLeaks(unittest.TestCase):

    def test_add_finding_keeps_the_raw_value_once(self):
        report = Report()
        add_finding(report, "name", "OrderRepository")
        add_finding(report, "name", "OrderRepository")
        add_finding(report, "ip", "10.0.0.1")
        self.assertEqual(report.leaks, [{"kind": "name", "value": "OrderRepository"},
                                        {"kind": "ip", "value": "10.0.0.1"}])
        self.assertEqual(len(report.findings), 2)

    def test_report_view_never_carries_the_values(self):
        report = Report()
        add_finding(report, "name", "OrderRepository")
        self.assertNotIn("OrderRepository", json.dumps(report_view(report)))


class TestLeakSpots(unittest.TestCase):

    def segments(self, new, header="header text", previous=None):
        messages = [{"role": "user", "content": new}]
        if previous is not None:
            messages.insert(0, {"role": "user", "content": previous})
        return compose.preview_segments({"messages": messages, "system": header})

    def test_name_is_a_whole_word_with_its_lines(self):
        segments = self.segments("a\nOrderRepo x\nfoo OrderRepo OrderRepository\nOrderRepo")
        spots = compose.leak_spots(segments, [{"kind": "name", "value": "OrderRepo"}])
        self.assertEqual(spots["leaks"], [{
            "kind": "name", "value": "OrderRepo",
            "places": [{"key": "new", "title": msg("preview.segmentNew"),
                        "lines": [2, 3, 4], "more": 0}]}])
        parts = spots["parts"]["new"]
        self.assertEqual("".join(part["text"] for part in parts), segments[-1]["text"])
        self.assertEqual([part["text"] for part in parts if part["leak"]], ["OrderRepo"] * 3)
        self.assertNotIn("header", spots["parts"])

    def test_term_and_host_ignore_case(self):
        segments = self.segments("BankXyz at API.Bank.com\nbankxyz")
        spots = compose.leak_spots(segments, [{"kind": "term", "value": "bankxyz"},
                                              {"kind": "host", "value": "api.bank.com"}])
        lines = [leak["places"][0]["lines"] for leak in spots["leaks"]]
        self.assertEqual(lines, [[1, 2], [1]])
        leaked = [part["text"] for part in spots["parts"]["new"] if part["leak"]]
        self.assertEqual(leaked, ["BankXyz", "API.Bank.com", "bankxyz"])

    def test_places_in_several_segments_and_line_cap(self):
        new = "\n".join(["ip 10.0.0.1"] * (compose.MAX_LEAK_LINES + 3))
        segments = self.segments(new, previous="old 10.0.0.1")
        leak = compose.leak_spots(segments, [{"kind": "ip", "value": "10.0.0.1"}])["leaks"][0]
        self.assertEqual([place["key"] for place in leak["places"]], ["previous", "new"])
        self.assertEqual(len(leak["places"][1]["lines"]), compose.MAX_LEAK_LINES)
        self.assertEqual(leak["places"][1]["more"], 3)

    def test_overlapping_leaks_merge_and_missing_ones_stay_listed(self):
        segments = self.segments("see https://acme.com/x now")
        spots = compose.leak_spots(segments, [
            {"kind": "url", "value": "https://acme.com/x"},
            {"kind": "host", "value": "acme.com"},
            {"kind": "name", "value": "Gone"},
            {"kind": "bogus", "value": "x"},
        ])
        self.assertEqual([leak["kind"] for leak in spots["leaks"]], ["url", "host", "name"])
        self.assertEqual(spots["leaks"][2]["places"], [])
        leaked = [part["text"] for part in spots["parts"]["new"] if part["leak"]]
        self.assertEqual(leaked, ["https://acme.com/x"])


class TestServicePreview(FakeProviderService):

    LEAKY = "mail a@b.com from 10.0.0.1"

    def test_preview_lists_the_leaks_and_nothing_is_stored(self):
        chat = self.create_chat()
        with raw_network():
            preview = self.call(self.service.preview, chat["id"],
                                {"message": self.LEAKY, "fragments": []})
            values = {(item["kind"], item["value"]) for item in preview["leaks"]}
            self.assertIn(("email", "a@b.com"), values)
            self.assertIn(("ip", "10.0.0.1"), values)
            self.assertEqual(len(preview["leaks"]), len(preview["findings"]))
            sent = self.call(self.service.send, chat["id"],
                             {"message": self.LEAKY, "fragments": []})
        self.assertFalse(sent["ok"])
        self.assertNotIn("leaks", sent["report"])
        with open(self.chat_file(chat["id"]), encoding="utf-8") as handle:
            self.assertNotIn("a@b.com", handle.read())


try:
    import PySide6  # noqa: F401
    HAS_QT = True
except ImportError:  # pragma: no cover - depends on the environment
    HAS_QT = False


@unittest.skipUnless(HAS_QT, "PySide6 is not installed")
class TestPreviewShape(unittest.TestCase):

    def test_shape_preview_leaks_and_parts(self):
        from codeveil.desktop.bridge.review import shape_preview
        data = {"messages": [{"role": "user", "content": "x\nuse OrderRepo"}],
                "system": "head", "markdown": "all",
                "report": {"errors": ["leak: original name in the output"]},
                "leaks": [{"kind": "name", "value": "OrderRepo"}]}
        shaped = shape_preview(data)
        self.assertEqual(shaped["leaks"], [{
            "kindKey": "preview.leakKind.name", "value": "OrderRepo",
            "places": [{"titleKey": "preview.segmentNew", "name": "", "lines": "2", "count": 1,
                        "more": 0}]}])
        new = [segment for segment in shaped["segments"] if segment["key"] == "new"][0]
        self.assertTrue(new["open"])
        self.assertEqual([part["leak"] for part in new["parts"]], [False, True])
        header = [segment for segment in shaped["segments"] if segment["key"] == "header"][0]
        self.assertEqual(header["parts"], [])
        self.assertFalse(header["open"])

    def test_shape_preview_without_leaks(self):
        from codeveil.desktop.bridge.review import shape_preview
        shaped = shape_preview({"markdown": "plain", "report": {}})
        self.assertEqual(shaped["leaks"], [])
        self.assertEqual(shaped["segments"][0]["parts"], [])


if __name__ == "__main__":
    unittest.main()


ANDROID_LAYOUT = """<?xml version="1.0" encoding="utf-8"?>
<androidx.constraintlayout.widget.ConstraintLayout
    xmlns:android="http://schemas.android.com/apk/res/android"
    xmlns:app="http://schemas.android.com/apk/res-auto"
    android:layout_width="match_parent"
    android:layout_height="match_parent">
    <androidx.appcompat.widget.Toolbar
        android:id="@+id/toolbar"
        android:layout_width="match_parent"
        android:layout_height="wrap_content"
        app:layout_constraintTop_toTopOf="parent" />
</androidx.constraintlayout.widget.ConstraintLayout>
"""
HOME_JAVA = """package com.shop.app.widget;

import android.app.Application;
import android.widget.Button;

public class Home {
    private Button widget;
    void run(Application app) {
        app.toString();
        widget.setText("x");
    }
}
"""


class TestXmlKeptWords(FakeProviderService):
    """A user name that is also a word Android keeps in a layout (the app:
    namespace prefix, `widget` of androidx...widget.Toolbar) is not a leak:
    the name is aliased in the code and the XML word is Android's."""

    def preview(self, fragments, message="review"):
        chat = self.create_chat()
        return self.call(self.service.preview, chat["id"],
                         {"message": message, "fragments": fragments})

    def test_layout_words_are_not_leaks(self):
        result = self.preview([
            {"filename": "Home.java", "label": "", "code": HOME_JAVA, "mode": "auto"},
            {"filename": "activity_main.xml", "label": "", "code": ANDROID_LAYOUT, "mode": "auto"},
        ])
        self.assertEqual(result["report"]["errors"], [], result["leaks"])
        content = result["messages"][-1]["content"]
        self.assertIn("app:layout_constraintTop_toTopOf", content)
        self.assertIn("androidx.appcompat.widget.Toolbar", content)
        self.assertNotIn("Application app", content)
        self.assertNotIn("Button widget", content)

    def test_a_real_name_in_the_code_is_still_a_leak(self):
        # The same names written in the message as code words still count.
        result = self.preview([
            {"filename": "Home.java", "label": "", "code": HOME_JAVA, "mode": "auto"},
            {"filename": "activity_main.xml", "label": "", "code": ANDROID_LAYOUT, "mode": "auto"},
        ], message="Why is Home slow?")
        self.assertNotIn("Home", result["messages"][-1]["content"].split("File:")[0][-40:])

    def test_mask_only_blanks_what_android_keeps(self):
        from codeveil.core.allowlist import Allowlist
        from codeveil.languages.xml import XML

        allowlist = Allowlist.load_default(active_units=("xml/android",))
        code = ('<androidx.appcompat.widget.Toolbar app:title="x" xmlns:app="u"/>\n'
                '<com.shop.widget.Banner acme:mode="on" xmlns:acme="u"'
                ' class="com.shop.widget.Card"/>\n'
                '<fragment android:name="androidx.navigation.fragment.NavHostFragment"/>')
        masked = XML.mask_kept(code, allowlist)
        self.assertEqual(len(masked), len(code))
        for gone in ("androidx.appcompat.widget.Toolbar", "app:title", "xmlns:app",
                     "androidx.navigation.fragment.NavHostFragment"):
            self.assertNotIn(gone, masked)
        # A custom prefix and the project's own class paths stay scanned.
        for kept in ("com.shop.widget.Banner", "acme:mode", "xmlns:acme",
                     'class="com.shop.widget.Card"'):
            self.assertIn(kept, masked)
        # Plain tag names are Android's own elements (<resources>, <string>).
        values = '<resources>\n    <plurals name="res_plurals_1">x</plurals>\n</resources>\n'
        masked = XML.mask_kept(values, allowlist)
        self.assertEqual(len(masked), len(values))
        for gone in ("resources", "plurals>"):
            self.assertNotIn(gone, masked)
        self.assertIn('name="res_plurals_1"', masked)

    def test_values_file_tags_are_not_leaks(self):
        # Owner (2026-12-18): `resources` (Android's context.resources, aliased
        # in the code) was reported as a leak in strings.xml: the <resources>
        # tags. Android keeps the name now, and plain tags are masked anyway.
        code = ("package com.example.shelf\nclass Shelf(context: android.content.Context) {\n"
                "    val plurals = 2\n    val label = context.resources.getString(R.string.shelf_title)\n}\n")
        values = ('<?xml version="1.0" encoding="utf-8"?>\n<!--\n  ~ strings.xml\n  -->\n<resources>\n'
                  '    <string name="shelf_title">Shelf</string>\n'
                  '    <plurals name="shelf_books"><item quantity="one">book</item></plurals>\n'
                  '</resources>\n')
        result = self.preview([
            {"filename": "Shelf.kt", "label": "", "code": code, "mode": "auto"},
            {"filename": "strings.xml", "label": "", "code": values, "mode": "auto"},
        ])
        self.assertEqual(result["report"]["errors"], [], result["leaks"])
        content = result["messages"][-1]["content"]
        self.assertIn("context.resources.getString", content)
        self.assertIn("<resources>", content)


class TestRouteInBackticks(FakeProviderService):
    """A full name written in backticks in the message (`com.shop.Cart`)
    gets the code rule: `com` stays, as in the code, and is no leak."""

    def test_first_route_segment_stays_and_is_not_a_leak(self):
        code = "package com.zorblax.qwvault\n\nclass SecretVault {\n    fun open(pin: String) = pin\n}\n"
        chat = self.create_chat()
        result = self.call(self.service.preview, chat["id"], {
            "message": "check `com.zorblax.qwvault.SecretVault`",
            "fragments": [{"filename": "SecretVault.kt", "label": "", "code": code, "mode": "auto"}]})
        self.assertEqual(result["report"]["errors"], [], result.get("leaks"))
        content = result["messages"][-1]["content"]
        self.assertIn("`com.pkg1.pkg2.Cls1`", content)
        self.assertNotIn("zorblax", content)
