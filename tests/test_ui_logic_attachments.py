"""Tests of codeveil.ui_logic.attachments (ports of web/attachments.js,
ranges.js, snippets.js and images.js, plus the language and variant rules
of the snippet dialog, the attachment pill and the AI code blocks)."""

import os
import tempfile
import unittest

from codeveil import languages
from codeveil.ui_logic import attachments as att
from codeveil.ui_logic.messages import msg

EXTS = [".kt", ".kts", ".xml"]


class TextHelperTests(unittest.TestCase):
    def test_count_lines(self):  # countLines
        for text, expected in [("", 0), ("a", 1), ("a\n", 1), ("a\nb", 2), ("a\n\n", 2), ("\n", 1)]:
            self.assertEqual(att.count_lines(text), expected, repr(text))

    def test_normalize_newlines(self):  # normalizeNewlines
        self.assertEqual(att.normalize_newlines("a\r\nb\rc\n"), "a\nb\nc\n")

    def test_format_size(self):  # formatSize
        self.assertEqual(att.format_size(512), "512 B")
        self.assertEqual(att.format_size(1536), "1.5 KB")
        self.assertEqual(att.format_size(1024 * 1024), "1.00 MB")

    def test_base_name_and_extension(self):  # baseName, extensionOf
        self.assertEqual(att.base_name("a/b\\C.kt"), "C.kt")
        self.assertEqual(att.extension_of("Main.KT"), ".kt")
        self.assertEqual(att.extension_of(".gitignore"), "")
        self.assertEqual(att.extension_of("noext"), "")
        self.assertEqual(att.extension_of(None), "")

    def test_ignored_folder_skips_root(self):  # inIgnoredFolder
        self.assertFalse(att.in_ignored_folder("build/src/A.kt"))
        self.assertTrue(att.in_ignored_folder("app/build/A.kt"))
        self.assertTrue(att.in_ignored_folder("app/src/Node_Modules/x/A.kt"))
        self.assertFalse(att.in_ignored_folder("A.kt"))
        self.assertFalse(att.in_ignored_folder(""))

    def test_line_segment(self):  # lineSegment
        full = "a\nb\nc\nd\n"
        self.assertEqual(att.line_segment(full, None, None), full)
        self.assertEqual(att.line_segment(full, 2, 3), "b\nc")
        self.assertEqual(att.line_segment(full, 4, 4), "d")
        self.assertEqual(att.line_segment("a\nb", 2, 2), "b")


ANDROID_XML = '<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"/>'
LANGS = att.language_entries()


def entry(language_id):
    return att.entry_by_id(LANGS, language_id)


class LanguageTests(unittest.TestCase):
    def test_entries_come_from_the_registry_sorted_by_id(self):
        ids = [e["id"] for e in LANGS]
        self.assertEqual(ids, sorted(ids))
        self.assertIn("kotlin", ids)
        self.assertEqual(entry("kotlin")["name_key"], "language.kotlin")
        self.assertEqual(entry("kotlin")["variants"], [])
        self.assertEqual(entry("xml")["variants"],
                         [{"id": "android", "name_key": "variant.xml.android"}])

    def test_entries_come_from_the_config_languages(self):
        config = [{"id": "xml", "extensions": [".XML"], "name_key": "language.xml", "tag": "xml",
                   "variants": [{"id": "android", "name_key": "variant.xml.android"}]},
                  {"id": "kotlin", "extensions": [".kt", ".kts"], "name_key": "language.kotlin",
                   "tag": "kotlin", "variants": []}]
        entries = att.language_entries(config)
        self.assertEqual([e["id"] for e in entries], ["kotlin", "xml"])
        self.assertEqual(entries[1]["extensions"], [".xml"])
        self.assertEqual(entries[1]["variants"][0]["id"], "android")
        # Without config: the registry's LanguageView.
        self.assertEqual(att.language_entries(), att.language_entries(languages.for_config()))

    def test_language_of_name_follows_the_extension(self):
        self.assertEqual(att.language_of_name("Main.KT", LANGS)["id"], "kotlin")
        self.assertEqual(att.language_of_name("pom.xml", LANGS)["id"], "xml")
        self.assertIsNone(att.language_of_name("noext", LANGS))
        self.assertIsNone(att.language_of_name("a.py", LANGS))

    def test_order_by_usage(self):  # D9
        self.assertEqual(att.order_by_usage(["b", "a", "c"], {}), ([], ["a", "b", "c"]))
        self.assertEqual(att.order_by_usage(["b", "a", "c", "d"], {"c": 1, "d": 3, "b": 1}),
                         (["d", "b", "c"], ["a"]))

    def test_usage_counts_blocks_and_fragments(self):  # usageByExtension
        usage = att.usage_by_extension(
            [{"filename_real": "A.xml"}, {"filename_real": "B.kt", "deleted": True}],
            [{"filename": "C.xml"}, {"filename": "noext"}])
        self.assertEqual(usage, {".xml": 2})
        self.assertEqual(att.usage_by_language([{"filename_real": "A.kts"}],
                                               [{"filename": "B.kt"}, {"filename": "c.xml"}], LANGS),
                         {"kotlin": 2, "xml": 1})

    def test_language_combo_alphabetical_in_a_new_chat(self):
        options = att.language_options(LANGS)
        ids = [e["id"] for e in options["items"]]
        self.assertEqual(ids, sorted(ids))
        self.assertEqual(options["divider"], -1)

    def test_language_combo_used_first_then_divider_then_rest(self):
        blocks = [{"filename_real": "a.xml"}, {"filename_real": "b.swift", "deleted": True}]
        fragments = [{"filename": "B.kt"}, {"filename": "C.kt"}]
        options = att.language_options(LANGS, blocks, fragments)
        ids = [e["id"] for e in options["items"]]
        self.assertEqual(ids[:2], ["kotlin", "xml"])
        self.assertEqual(ids[2:], sorted(ids[2:]))
        self.assertEqual(options["divider"], 2)
        # Every language used: no divider.
        every = [{"filename": "x" + e["extensions"][0]} for e in LANGS]
        self.assertEqual(att.language_options(LANGS, [], every)["divider"], -1)

    def test_file_filter_extensions_used_first(self):
        exts = att.supported_extensions(LANGS, fragments=[{"filename": "a.xml"}])
        self.assertEqual(exts[0], ".xml")
        self.assertEqual(exts[1:], sorted(exts[1:]))
        self.assertEqual(att.supported_extensions(LANGS), att.all_extensions(LANGS))

    def test_last_language_preselection(self):  # D12
        self.assertEqual(att.last_language([], [], LANGS), "")
        self.assertEqual(att.last_language([{"filename_real": "a.xml"}], [], LANGS), "xml")
        self.assertEqual(att.last_language([{"filename_real": "a.xml"}], [{"filename": "B.kt"}], LANGS),
                         "kotlin")
        self.assertEqual(att.last_language([{"filename_real": "a.xml", "deleted": True}], [], LANGS), "")

    def test_variant_options_only_for_languages_with_variants(self):
        self.assertEqual(att.variant_options(entry("kotlin")), [])
        self.assertEqual(att.variant_options(None), [])
        self.assertEqual([v["id"] for v in att.variant_options(entry("xml"))], ["", "android"])
        self.assertEqual(att.variant_options(entry("xml"))[0]["name_key"], "variant.generic")

    def test_rename_for_language(self):
        self.assertEqual(att.rename_for_language("Main.kt", entry("xml")), "Main.xml")
        self.assertEqual(att.rename_for_language("Main.kts", entry("kotlin")), "Main.kts")
        self.assertEqual(att.rename_for_language("Main", entry("xml")), "Main")
        self.assertEqual(att.rename_for_language("a.txt", entry("kotlin")), "a.kt")
        self.assertEqual(att.rename_for_language("Main.kt", None), "Main.kt")

    def test_detection_sets_auto_and_stops_after_a_manual_choice(self):
        self.assertEqual(att.detect_variant(entry("xml"), ANDROID_XML), "android")
        self.assertEqual(att.detect_variant(entry("xml"), "<project/>"), "")
        self.assertEqual(att.detect_variant(entry("kotlin"), ANDROID_XML), "")
        state = att.variant_after_detection(False, "", "android")
        self.assertEqual(state, {"variant": "android", "auto": True, "glow": True})
        # The same detection again: no new glow, the tag stays.
        self.assertEqual(att.variant_after_detection(False, "android", "android"),
                         {"variant": "android", "auto": True, "glow": False})
        self.assertEqual(att.variant_after_detection(False, "android", ""),
                         {"variant": "", "auto": False, "glow": False})
        # Touched: the user's choice is final.
        self.assertEqual(att.variant_after_detection(True, "", "android"),
                         {"variant": "", "auto": False, "glow": False})

    def test_auto_tag(self):
        self.assertTrue(att.auto_tag({"variant": "android", "variant_auto": True}))
        self.assertFalse(att.auto_tag({"variant": "android", "variant_auto": False}))
        self.assertFalse(att.auto_tag({"variant": "", "variant_auto": True}))
        self.assertFalse(att.auto_tag({}))

    def test_large_text_threshold(self):
        self.assertFalse(att.is_large_text(""))
        self.assertFalse(att.is_large_text("x\n" * att.LARGE_LINES))
        self.assertTrue(att.is_large_text("x\n" * (att.LARGE_LINES + 1)))
        self.assertTrue(att.is_large_text("x" * (att.LARGE_BYTES + 1)))
        # Bytes, not characters.
        self.assertTrue(att.is_large_text("\u00e9" * (att.LARGE_BYTES // 2 + 1)))

    def test_pill_label_with_and_without_variant(self):
        plain = att.pill_label({"filename": "A.kt"}, LANGS)
        self.assertEqual(plain.as_dict(), {"key": "attachment.pill", "params": {
            "name": "A.kt", "language": {"key": "language.kotlin", "params": {}}}})
        generic = att.pill_label({"filename": "pom.xml", "variant": ""}, LANGS)
        self.assertEqual(generic.key, "attachment.pill")
        android = att.pill_label({"filename": "a.xml", "variant": "android"}, LANGS)
        self.assertEqual(android.as_dict(), {"key": "attachment.pillVariant", "params": {
            "name": "a.xml", "language": {"key": "language.xml", "params": {}},
            "variant": {"key": "variant.xml.android", "params": {}}}})


class BlockLanguageTests(unittest.TestCase):
    def test_options_chat_units_first_then_rest_then_plain_text(self):
        blocks = [{"filename_real": "a.xml", "variant": "android"}, {"filename_real": "B.kt"},
                  {"filename_real": "c.swift", "deleted": True}]
        options = att.block_language_options(blocks, LANGS)
        units = [(i["language"], i["variant"]) for i in options["items"]]
        self.assertEqual(units[:2], [("kotlin", ""), ("xml", "android")])
        self.assertEqual(units[-1], ("", ""))
        rest = units[2:-1]
        self.assertEqual(rest, sorted(rest))
        self.assertIn(("xml", ""), rest)
        self.assertEqual(options["dividers"], [2, len(units) - 1])
        self.assertEqual(options["items"][1]["label"].as_dict(), {
            "key": "language.withVariant", "params": {
                "language": {"key": "language.xml", "params": {}},
                "variant": {"key": "variant.xml.android", "params": {}}}})
        self.assertEqual(options["items"][-1]["label"], msg("timeline.plainText"))

    def test_options_in_a_chat_without_blocks(self):
        options = att.block_language_options([], LANGS)
        self.assertEqual(options["dividers"], [len(options["items"]) - 1])

    def test_block_state(self):
        state = att.block_language_state({"language": "kotlin", "source": "single"}, LANGS)
        self.assertEqual((state["language"], state["auto"], state["unknown"]), ("kotlin", True, False))
        state = att.block_language_state({"language": "xml", "variant": "android",
                                          "source": "tag", "variant_auto": True}, LANGS)
        self.assertTrue(state["auto"])
        state = att.block_language_state({"language": "xml", "variant": "android",
                                          "source": "user", "variant_auto": False}, LANGS)
        self.assertFalse(state["auto"])
        self.assertTrue(att.block_language_state({"language": "", "source": "none"}, LANGS)["unknown"])
        # No language fields: plain text, no warning.
        self.assertEqual(att.block_language_state({"lang": "swift"}, LANGS)["language"], "")


class RangeTests(unittest.TestCase):
    def test_parse_range_valid(self):  # parseRange
        self.assertEqual(att.parse_range("2", "5", 10), att.RangeResult(2, 5))
        self.assertEqual(att.parse_range("", "5", 10), att.RangeResult(1, 5))
        self.assertEqual(att.parse_range(" 3 ", "", 10), att.RangeResult(3, 10))

    def test_parse_range_whole_file_is_none(self):
        self.assertEqual(att.parse_range("", "", 10), att.RangeResult())
        self.assertEqual(att.parse_range("1", "10", 10), att.RangeResult())

    def test_parse_range_errors(self):
        self.assertEqual(att.parse_range("a", "", 10).error, msg("range.integers"))
        self.assertEqual(att.parse_range("-1", "", 10).error, msg("range.integers"))
        self.assertEqual(att.parse_range("1.5", "", 10).error, msg("range.integers"))
        bounds = msg("range.bounds", total=10)
        self.assertEqual(att.parse_range("0", "", 10).error, bounds)
        self.assertEqual(att.parse_range("", "11", 10).error, bounds)
        self.assertEqual(att.parse_range("6", "5", 10).error, bounds)

    def test_chip_detail(self):  # rangeText, chipDetail
        frag = {"filename": "a.kt", "code": "b\nc", "full": "a\nb\nc\n", "from": 2, "to": 3}
        self.assertEqual(att.chip_detail(frag), {"range": "2-3", "lines": msg("range.lines", count=2)})
        plain = {"filename": "a.kt", "code": "x"}
        self.assertEqual(att.chip_detail(plain)["range"], "")
        whole = {"filename": "a.kt", "code": "x", "full": "x", "from": None, "to": None}
        self.assertEqual(att.range_text(whole), "")

    def test_apply_range(self):
        frag = {"filename": "a.kt", "code": "a\nb\nc", "full": "a\nb\nc"}
        att.apply_range(frag, att.parse_range("2", "3", 3))
        self.assertEqual((frag["code"], frag["from"], frag["to"]), ("b\nc", 2, 3))
        att.apply_range(frag, att.parse_range("", "", 3))
        self.assertEqual((frag["code"], frag["from"]), ("a\nb\nc", None))


class SnippetTests(unittest.TestCase):
    def test_new_snippet_gets_the_language_main_extension(self):  # saveFragment
        frags = []
        self.assertIsNone(att.save_fragment(frags, " Main ", "code", entry("kotlin"), LANGS))
        self.assertEqual(frags, [{"filename": "Main.kt", "label": "", "code": "code", "mode": "auto",
                                  "variant": "", "variant_auto": False}])

    def test_any_supported_extension_is_accepted_in_one_chat(self):
        frags = []
        for name in ("A.kt", "b.swift", "C.java", "d.xml", "build.gradle"):
            self.assertIsNone(att.save_fragment(frags, name, "x", None, LANGS), name)
        self.assertEqual(len(frags), 5)

    def test_name_required_language_required_and_extension_checked(self):
        frags = []
        self.assertEqual(att.save_fragment(frags, "  ", "x", entry("kotlin"), LANGS),
                         msg("snippet.nameRequired"))
        error = att.save_fragment(frags, "a.py", "x", entry("kotlin"), LANGS)
        self.assertEqual(error, msg("snippet.onlyExtensions", list=", ".join(att.all_extensions(LANGS))))
        # No language chosen and no extension: nothing decides the language.
        self.assertEqual(att.save_fragment(frags, "Main", "x", None, LANGS).key, "snippet.onlyExtensions")
        # A name with a dot only at the start gets the main extension appended.
        self.assertIsNone(att.save_fragment(frags, ".hidden", "x", entry("kotlin"), LANGS))
        self.assertEqual(frags[0]["filename"], ".hidden.kt")

    def test_the_extension_decides_over_the_combo(self):
        frags = []
        self.assertIsNone(att.save_fragment(frags, "a.xml", ANDROID_XML, entry("kotlin"), LANGS,
                                            variant="nope", variant_auto=False))
        # An unknown variant for the language is replaced by detection.
        self.assertEqual((frags[0]["variant"], frags[0]["variant_auto"]), ("android", True))

    def test_variant_is_stored_with_its_auto_state(self):
        frags = []
        att.save_fragment(frags, "a", ANDROID_XML, entry("xml"), LANGS, variant="android",
                          variant_auto=True)
        att.save_fragment(frags, "b", ANDROID_XML, entry("xml"), LANGS, variant="", variant_auto=False)
        self.assertEqual([(f["filename"], f["variant"], f["variant_auto"]) for f in frags],
                         [("a.xml", "android", True), ("b.xml", "", False)])
        self.assertEqual(att.fragments_payload(frags)[0]["variant"], "android")
        self.assertEqual(att.fragments_payload(frags)[1]["variant"], "")

    def test_same_name_merges_and_becomes_fixed_text(self):
        frags = [{"filename": "A.kt", "label": "", "code": "one", "mode": "auto",
                  "full": "one", "from": None, "to": None}]
        self.assertIsNone(att.save_fragment(frags, "a.KT", "two", entry("kotlin"), LANGS))
        self.assertEqual(len(frags), 1)
        self.assertEqual(frags[0]["code"], "one\n\ntwo")
        self.assertNotIn("full", frags[0])
        self.assertNotIn("from", frags[0])

    def test_merge_into_empty_existing(self):
        frags = [{"filename": "A.kt", "label": "", "code": "", "mode": "auto"}]
        att.save_fragment(frags, "A.kt", "two", entry("kotlin"), LANGS)
        self.assertEqual(frags[0]["code"], "two")

    def test_edit_rename_and_duplicate(self):
        a = {"filename": "A.kt", "label": "", "code": "a", "mode": "auto"}
        b = {"filename": "B.kt", "label": "", "code": "b", "mode": "auto"}
        frags = [a, b]
        self.assertEqual(att.save_fragment(frags, "b.kt", "x", entry("kotlin"), LANGS, editing=a),
                         msg("snippet.duplicateName"))
        self.assertEqual(a["filename"], "A.kt")
        self.assertIsNone(att.save_fragment(frags, "A.kt", "new", entry("kotlin"), LANGS, editing=a))
        self.assertEqual(a["code"], "new")

    def test_edit_attachment_applies_range_variant_and_reports_error(self):
        a = {"filename": "A.xml", "label": "", "code": "1\n2\n3", "mode": "auto",
             "full": "1\n2\n3", "from": None, "to": None, "variant": "", "variant_auto": True}
        frags = [a]
        error = att.save_fragment(frags, "A.xml", "ignored", entry("xml"), LANGS, editing=a,
                                  from_text="2", to_text="9")
        self.assertEqual(error, msg("range.bounds", total=3))
        self.assertEqual(a["code"], "1\n2\n3")
        self.assertIsNone(att.save_fragment(frags, "A.xml", "ignored", entry("xml"), LANGS, editing=a,
                                            from_text="2", to_text="3", variant="android"))
        self.assertEqual((a["code"], a["from"], a["to"]), ("2\n3", 2, 3))
        self.assertEqual((a["variant"], a["variant_auto"]), ("android", False))

    def test_payload_sends_only_name_code_and_variant(self):  # fragmentsPayload
        frag = {"filename": "A.kt", "label": "", "code": "2", "mode": "auto",
                "full": "1\n2", "from": 2, "to": 2, "extra": "secret", "variant": "",
                "variant_auto": False}
        self.assertEqual(att.fragments_payload([frag]),
                         [{"filename": "A.kt", "label": "", "code": "2", "mode": "auto",
                           "variant": "", "source": ""}])
        # A fragment that never got a variant asks the service to detect it.
        self.assertEqual(att.fragments_payload([{"filename": "A.kt"}])[0]["variant"], "auto")


class SelectionTests(unittest.TestCase):
    def entry(self, name, rel="", size=10, text="a\nb\n"):
        return att.FileEntry(name, rel, size), text

    def process(self, items, exts=EXTS):
        texts = {id(e): t for e, t in items}
        return att.process_files([e for e, _ in items], exts, read_text=lambda e: texts[id(e)])

    def test_classify(self):  # classifyFiles
        files = [att.FileEntry("A.kt", "root/A.kt"), att.FileEntry("B.png", "root/B.png"),
                 att.FileEntry("C.kt", "root/build/C.kt")]
        result = att.classify(files, EXTS)
        self.assertEqual(([f.name for f in result["candidates"]], result["unsupported"],
                          result["ignored"]), (["A.kt"], 1, 1))

    def test_none_supported_and_too_many(self):  # processFiles
        selection = self.process([self.entry("a.png")])
        self.assertEqual(selection.error, msg("attach.noneSupported", list=".kt, .kts, .xml", total=1))
        many = [att.FileEntry("f%d.kt" % i, size=1) for i in range(301)]
        selection = att.process_files(many, EXTS, read_text=lambda e: "x")
        self.assertEqual(selection.error, msg("attach.tooMany", found=301, max=300))
        self.assertEqual(att.process_files([], EXTS), att.Selection())

    def test_rows_sorted_with_location_and_summary(self):
        selection = self.process([self.entry("b.kt", "r/x/b.kt"), self.entry("A.kt", "r/y/A.kt"),
                                  self.entry("c.txt", "r/c.txt"), self.entry("g.kt", "r/build/g.kt")])
        self.assertIsNone(selection.error)
        self.assertEqual([(r.name, r.location) for r in selection.rows], [("A.kt", "r/y"), ("b.kt", "r/x")])
        self.assertTrue(selection.with_location)
        self.assertEqual(selection.summary.params["folders"],
                         "build/, .git/, .gradle/, .idea/, node_modules/, pods/, deriveddata")
        self.assertEqual((selection.summary.params["other"], selection.summary.params["ignored"],
                          selection.summary.params["supported"], selection.summary.params["total"]),
                         (1, 1, 2, 4))

    def test_no_location_for_loose_files(self):
        selection = self.process([self.entry("a.kt")])
        self.assertFalse(selection.with_location)

    def test_blockers(self):  # readFile
        too_big = att.build_row(att.FileEntry("a.kt", size=att.ATTACHMENT_LIMITS["max_total_bytes"] + 1),
                                lambda: "x")
        self.assertEqual(too_big.blocker.key, "attach.overTotal")
        binary = att.build_row(att.FileEntry("a.kt", size=3), lambda: "a\x00b")
        self.assertEqual((binary.blocker, binary.text), (msg("attach.notText"), ""))

        def boom():
            raise OSError("denied")
        self.assertEqual(att.build_row(att.FileEntry("a.kt", size=3), boom).blocker, msg("attach.unreadable"))

    def test_row_normalizes_newlines_and_counts_lines(self):
        row = att.build_row(att.FileEntry("a.kt", size=6), lambda: "a\r\nb\r\n")
        self.assertEqual((row.text, row.lines), ("a\nb\n", 2))

    def test_large_unchecked_and_no_same_name_notice(self):  # computeNotices
        big = att.Row("big.kt", lines=2001, bytes=10)
        heavy = att.Row("heavy.kt", lines=5, bytes=200 * 1024 + 1)
        ok = att.Row("ok.kt", lines=5, bytes=10)
        twin1, twin2 = att.Row("Twin.kt", lines=1, bytes=1), att.Row("twin.KT", lines=1, bytes=1)
        blocked = att.Row("bad.kt", lines=None, bytes=5 * 1024 * 1024, blocker=msg("attach.notText"))
        rows = [big, heavy, ok, twin1, twin2, blocked]
        att.compute_notices(rows)
        self.assertEqual([r.checked for r in rows], [False, False, True, True, True, False])
        self.assertEqual(big.notices[0].key, "attach.large")
        self.assertEqual((twin1.notices, twin2.notices), ([], []))
        self.assertEqual(blocked.notices, [msg("attach.notText")])
        self.assertEqual([r.large for r in rows], [True, True, False, False, False, True])

    def test_check_all_skips_large_files_and_uncheck_all_does_not(self):
        big = att.Row("big.kt", lines=2001, bytes=10)
        ok = att.Row("ok.kt", lines=5, bytes=10)
        blocked = att.Row("bad.kt", lines=None, bytes=5, blocker=msg("attach.notText"))
        rows = [big, ok, blocked]
        att.compute_notices(rows)
        att.check_all(rows, False)
        self.assertEqual([r.checked for r in rows], [False, False, False])
        att.check_all(rows, True)
        self.assertEqual([r.checked for r in rows], [False, True, False])
        big.checked = True  # checked one by one
        att.check_all(rows, True)
        self.assertEqual([r.checked for r in rows], [True, True, False])
        att.check_all(rows, False)
        self.assertEqual([r.checked for r in rows], [False, False, False])

    def test_name_errors(self):  # nameError
        def row(name):
            return att.Row(name, lines=1, bytes=1, checked=True)
        frags = [{"filename": "Taken.kt", "code": ""}]
        cases = [(" ", "attach.nameRequired"), ("a/b.kt", "attach.noFolders"), ("a\\b.kt", "attach.noFolders"),
                 ("a.png", "attach.unsupportedExtension"), ("Taken.KT", "attach.snippetExists")]
        for name, key in cases:
            self.assertEqual(att.name_error(row(name), {}, EXTS, frags).key, key, name)
        self.assertEqual(att.name_error(row("a.kt"), {("a.kt", ""): 2}, EXTS, frags),
                         msg("attach.repeatedName"))
        self.assertIsNone(att.name_error(row("a.kt"), {("a.kt", ""): 1}, EXTS, frags))

    def test_evaluate_selection_blockers(self):  # evaluateSelection
        r1 = att.Row("a.kt", text="aa", lines=1, bytes=2, checked=True)
        r2 = att.Row("b.kt", text="bb", lines=1, bytes=2, checked=False)
        evaluation = att.evaluate_selection([r1, r2], [], EXTS)
        self.assertTrue(evaluation.can_add)
        self.assertEqual(evaluation.status.params, {"checked": 1, "count": 1, "max": 30,
                                                    "size": "2 B", "maxSize": "1.00 MB"})
        r1.checked = False
        self.assertEqual(att.evaluate_selection([r1, r2], [], EXTS).blocker, msg("attach.checkOne"))
        r1.checked = r2.checked = True
        r2.name = "a.kt"
        evaluation = att.evaluate_selection([r1, r2], [], EXTS)
        self.assertEqual(evaluation.blocker, msg("attach.fixNames"))
        self.assertEqual(sorted(evaluation.row_errors), [0, 1])

    def test_evaluate_selection_caps(self):
        rows = [att.Row("f%d.kt" % i, lines=1, bytes=1, checked=True) for i in range(5)]
        frags = [{"filename": "x%d.kt" % i, "code": ""} for i in range(26)]
        self.assertEqual(att.evaluate_selection(rows, frags, EXTS).blocker,
                         msg("attach.tooManySnippets", max=30))
        big = att.Row("big.kt", lines=1, bytes=att.ATTACHMENT_LIMITS["max_total_bytes"], checked=True)
        pending = [{"filename": "p.kt", "code": "xx"}]
        self.assertEqual(att.evaluate_selection([big], pending, EXTS).blocker,
                         msg("attach.tooMuchText", size="1.00 MB"))

    def test_add_selected_keeps_full_text_and_trims_name(self):  # addSelected
        r1 = att.Row(" a.kt ", text="1\n2", lines=2, bytes=3, checked=True)
        r2 = att.Row("b.kt", text="x", lines=1, bytes=1, checked=False)
        new = att.add_selected([r1, r2], [], EXTS)
        self.assertEqual(new, [{"filename": "a.kt", "label": "", "code": "1\n2", "mode": "auto",
                                "full": "1\n2", "from": None, "to": None,
                                "variant": "", "variant_auto": True, "source": ""}])
        r1.name = "a.png"
        self.assertIsNone(att.add_selected([r1, r2], [], EXTS))

    def test_add_selected_detects_the_variant_on_the_whole_text(self):
        row = att.Row("main.xml", text=ANDROID_XML, lines=1, bytes=10, checked=True)
        new = att.add_selected([row], [], EXTS)
        self.assertEqual((new[0]["variant"], new[0]["variant_auto"]), ("android", True))
        self.assertTrue(att.auto_tag(new[0]))

    def test_read_local_text(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "A.kt")
            with open(path, "wb") as handle:
                handle.write(b"\xef\xbb\xbfa\r\nb\xff\n")
            self.assertEqual(att.read_local_text(path), "a\nb\ufffd\n")
            row = att.build_row(att.FileEntry("A.kt", size=os.path.getsize(path), path=path))
            self.assertEqual(row.lines, 2)
            missing = att.build_row(att.FileEntry("B.kt", size=1, path=os.path.join(folder, "B.kt")))
            self.assertEqual(missing.blocker, msg("attach.unreadable"))


class ImageTests(unittest.TestCase):
    def test_is_image(self):  # isImage
        self.assertTrue(att.is_image("image/png"))
        self.assertFalse(att.is_image("text/plain"))
        self.assertFalse(att.is_image(None))

    def test_limits(self):  # addImages
        self.assertEqual(att.check_image(10, 1), msg("images.max", max=10))
        self.assertEqual(att.check_image(0, 9 * 1024 * 1024), msg("images.tooLarge", size="8.00 MB"))
        self.assertIsNone(att.check_image(9, 8 * 1024 * 1024))

    def test_names(self):
        self.assertEqual(att.image_name("photo.jpg", "image/jpeg", 0), "photo.jpg")
        self.assertEqual(att.image_name("image.png", "image/png", 2), "image-3.png")
        self.assertEqual(att.image_name("", "image/svg+xml", 0), "image-1.svgxml")
        self.assertEqual(att.image_name("", "image/", 0), "image-1.png")

    def test_something_to_send(self):  # hasSomethingToSend
        self.assertEqual(att.has_something_to_send("hi", [], [object()]), msg("images.notSent"))
        self.assertEqual(att.has_something_to_send("  ", [], []), msg("send.nothing"))
        self.assertIsNone(att.has_something_to_send("  ", [{"filename": "a.kt"}], []))
        self.assertIsNone(att.has_something_to_send("hi", [], []))


class GroupTests(unittest.TestCase):
    def test_attachment_group(self):
        self.assertEqual(att.attachment_group("", ""), "snippet")
        self.assertEqual(att.attachment_group("notes", ""), "snippet")
        self.assertEqual(att.attachment_group("", "/src/A.kt"), "file")
        self.assertEqual(att.attachment_group("search/ui", "/src/search/ui/A.kt"), "folder")
        self.assertEqual(att.attachment_group("base/core", ""), "pr")
        self.assertEqual(att.attachment_group("head/core", ""), "pr")
