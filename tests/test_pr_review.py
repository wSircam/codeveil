"""Pull request review from a link: link parsing, hunks and ranges, the
snippets built from a fake `gh`, error mapping, and the composer flow (the
link is read, the box gets the snippets, nothing of the link travels)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from codeveil import languages, pr_review  # noqa: E402
from codeveil.errors import ErrorCode  # noqa: E402
from codeveil.pr_review import PullRequestError, Target  # noqa: E402

try:
    import PySide6  # noqa: F401
    HAVE_QT = True
except ImportError:  # pragma: no cover - depends on the environment
    HAVE_QT = False

from service_base import FakeProviderService  # noqa: E402

if HAVE_QT:
    from test_desktop_composer import BridgeMixin  # noqa: E402
    from test_desktop_shell import spin_until  # noqa: E402
else:  # pragma: no cover
    class BridgeMixin:  # `object` would break the MRO of TestComposerFlow
        pass

LINK = "https://github.com/acme-bank/payments-app/pull/42"
BASE_SHA = "a" * 40
HEAD_SHA = "b" * 40
MERGE_BASE = "c" * 40

BASE_FILE = "".join(
    ["package com.acmebank.payments\n", "\n", "class TransferService {\n"]
    + ["    val line%d = %d\n" % (n, n) for n in range(1, 41)]
    + ["    fun fee(amount: Int) = amount * 3\n", "}\n"])
HEAD_FILE = BASE_FILE.replace("amount * 3", "amount * 7 + 1500")
PATCH = "@@ -44,1 +44,1 @@ class TransferService {\n-    fun fee(amount: Int) = amount * 3\n+    fun fee(amount: Int) = amount * 7 + 1500\n"
NEW_FILE = "class LimitChecker {\n    fun ok(x: Int) = x < 99\n}\n"


class FakeGh:
    """Answers the gh api calls of one pull request."""

    def __init__(self, files=None, contents=None, fail=None):
        self.calls = []
        self.files = files if files is not None else [
            {"filename": "app/src/main/java/com/acmebank/TransferService.kt",
             "status": "modified", "patch": PATCH},
            {"filename": "app/src/main/java/com/acmebank/LimitChecker.kt",
             "status": "added", "patch": "@@ -0,0 +1,3 @@\n+class LimitChecker {\n"},
            {"filename": "scripts/deploy.py", "status": "modified", "patch": "@@ -1 +1 @@\n"},
            {"filename": "docs/logo.png", "status": "modified"},
        ]
        self.contents = contents if contents is not None else {
            ("app/src/main/java/com/acmebank/TransferService.kt", MERGE_BASE): BASE_FILE,
            ("app/src/main/java/com/acmebank/TransferService.kt", HEAD_SHA): HEAD_FILE,
            ("app/src/main/java/com/acmebank/LimitChecker.kt", HEAD_SHA): NEW_FILE,
        }
        self.fail = fail

    def __call__(self, args, accept_raw=False):
        path = args[0]
        self.calls.append(path)
        if self.fail is not None:
            raise self.fail
        if path in ("repos/acme-bank/payments-app/pulls/42", "repos/acme-bank/payments-app/pulls/43"):
            return json.dumps({"base": {"sha": BASE_SHA}, "head": {"sha": HEAD_SHA}})
        if path.startswith("repos/acme-bank/payments-app/compare/"):
            return json.dumps({"merge_base_commit": {"sha": MERGE_BASE}, "files": self.files})
        if "/contents/" in path:
            assert accept_raw
            file_path, ref = path.split("/contents/", 1)[1].split("?ref=")
            key = (file_path, ref)
            if key not in self.contents:
                raise PullRequestError(ErrorCode.PR_NOT_FOUND, "missing")
            return self.contents[key]
        raise AssertionError(path)


class TestLinks(unittest.TestCase):
    def test_pull_links(self):
        self.assertEqual(pr_review.parse_link(LINK), Target("acme-bank", "payments-app", 42))
        for link in (LINK + "/files", LINK + "/", LINK + "#discussion", "  " + LINK + "\n"):
            self.assertEqual(pr_review.parse_link(link).number, 42, link)

    def test_compare_links(self):
        target = pr_review.parse_link(
            "https://github.com/acme/app/compare/main...feature/limits")
        self.assertEqual((target.base, target.head), ("main", "feature/limits"))
        target = pr_review.parse_link("https://github.com/acme/app/compare/main...me:fix")
        self.assertEqual(target.head, "me:fix")

    def test_not_links(self):
        for text in ("", "review " + LINK, "http://github.com/a/b/pull/1",
                     "https://gitlab.com/a/b/pull/1", "https://github.com/a/b/issues/1",
                     "https://github.com/a/b/compare/main", LINK + " please"):
            self.assertIsNone(pr_review.parse_link(text), text)


class TestFindLink(unittest.TestCase):
    def test_link_inside_a_sentence(self):
        self.assertEqual(pr_review.find_link(LINK), (LINK, ""))
        self.assertEqual(pr_review.find_link("please check " + LINK + " for leaks"),
                         (LINK, "please check for leaks"))
        self.assertEqual(pr_review.find_link("see (" + LINK + ")."), None)  # glued before
        self.assertEqual(pr_review.find_link("see " + LINK + ")."), (LINK, "see"))
        self.assertEqual(pr_review.find_link(LINK + "/files\nfocus on nulls"),
                         (LINK + "/files", "focus on nulls"))

    def test_no_link(self):
        for text in ("", "no link here", "https://github.com/a/b/issues/1 x"):
            self.assertIsNone(pr_review.find_link(text), text)


class TestRanges(unittest.TestCase):
    def test_hunks(self):
        patch = "@@ -10,3 +10,4 @@ fun a()\n x\n@@ -50 +51 @@\n"
        self.assertEqual(pr_review.hunks(patch), [(10, 3, 10, 4), (50, 1, 51, 1)])

    def test_ranges_add_context_and_merge(self):
        self.assertEqual(pr_review.line_ranges([(10, 2), (20, 1)], 100, context=3),
                         [(7, 14), (17, 23)])
        self.assertEqual(pr_review.line_ranges([(10, 2), (15, 1)], 100, context=3),
                         [(7, 18)])
        self.assertEqual(pr_review.line_ranges([(1, 1), (99, 5)], 100, context=3),
                         [(1, 4), (96, 100)])
        self.assertEqual(pr_review.line_ranges([(5, 1)], 0), [])

    def test_snippet_markers(self):
        kotlin = languages.by_filename("A.kt")
        xml = languages.by_filename("a.xml")
        text = "".join("l%d\n" % n for n in range(1, 31))
        snippet = pr_review.side_snippet(text, [(15, 1)], kotlin, "head")
        self.assertTrue(snippet.startswith("//@ai head, lines 7-23\nl7\n"))
        self.assertTrue(snippet.endswith("l23\n"))
        snippet = pr_review.side_snippet(text, [(1, 1)], xml, "base")
        self.assertTrue(snippet.startswith("<!--@ai base, lines 1-9 -->\n"))


class TestFetch(unittest.TestCase):
    def test_snippets_of_a_pull_request(self):
        gh = FakeGh()
        review = pr_review.fetch_review(LINK, gh=gh)
        self.assertEqual(review.files, 4)
        self.assertEqual(
            [(f["filename"], f["label"]) for f in review.fragments],
            [("TransferService.kt", "base/app/src/main/java/com/acmebank"),
             ("TransferService.kt", "head/app/src/main/java/com/acmebank"),
             ("LimitChecker.kt", "head/app/src/main/java/com/acmebank")])
        base, head = review.fragments[0]["code"], review.fragments[1]["code"]
        self.assertIn("//@ai base, lines 36-45", base)
        self.assertIn("amount * 3", base)
        self.assertIn("amount * 7 + 1500", head)
        # Only the changed range and its context, not the whole file.
        self.assertNotIn("line1 =", head)
        self.assertEqual(review.skipped, [
            {"path": "scripts/deploy.py", "reason": pr_review.SKIP_UNSUPPORTED},
            {"path": "docs/logo.png", "reason": pr_review.SKIP_BINARY}])
        # The base side is read at the merge base, the head side at the head.
        self.assertIn("repos/acme-bank/payments-app/compare/%s...%s" % (BASE_SHA, HEAD_SHA),
                      gh.calls)

    def test_removed_file_is_skipped_and_not_downloaded(self):
        gh = FakeGh(files=[{"filename": "A.kt", "status": "removed",
                            "patch": "@@ -1,3 +0,0 @@\n"},
                           {"filename": "B.kt", "status": "added", "patch": "@@ -0,0 +1,1 @@\n"}],
                    contents={("A.kt", MERGE_BASE): NEW_FILE, ("B.kt", HEAD_SHA): NEW_FILE})
        review = pr_review.fetch_review(LINK, gh=gh)
        self.assertEqual([f["filename"] for f in review.fragments], ["B.kt"])
        self.assertEqual(review.skipped, [{"path": "A.kt", "reason": pr_review.SKIP_REMOVED}])
        self.assertFalse([c for c in gh.calls if "/contents/A.kt" in c])

    def test_renamed_file_reads_its_old_path(self):
        gh = FakeGh(files=[{"filename": "B.kt", "previous_filename": "A.kt",
                            "status": "renamed", "patch": "@@ -1,1 +1,1 @@\n"}],
                    contents={("A.kt", MERGE_BASE): NEW_FILE, ("B.kt", HEAD_SHA): NEW_FILE})
        review = pr_review.fetch_review(LINK, gh=gh)
        self.assertEqual([f["filename"] for f in review.fragments], ["A.kt", "B.kt"])

    def test_unreadable_and_too_large_files_are_skipped(self):
        gh = FakeGh(contents={
            ("app/src/main/java/com/acmebank/LimitChecker.kt", HEAD_SHA): NEW_FILE})
        review = pr_review.fetch_review(LINK, gh=gh)
        self.assertIn({"path": "app/src/main/java/com/acmebank/TransferService.kt",
                       "reason": pr_review.SKIP_UNREADABLE}, review.skipped)
        with mock.patch.object(pr_review, "MAX_TOTAL_CHARS", 10):
            with self.assertRaises(PullRequestError) as caught:
                pr_review.fetch_review(LINK, gh=FakeGh())
        self.assertEqual(caught.exception.code, ErrorCode.PR_NO_SUPPORTED_FILES)

    def test_no_supported_file(self):
        gh = FakeGh(files=[{"filename": "a.py", "status": "modified", "patch": "@@ -1 +1 @@"}])
        with self.assertRaises(PullRequestError) as caught:
            pr_review.fetch_review(LINK, gh=gh)
        self.assertEqual(caught.exception.code, ErrorCode.PR_NO_SUPPORTED_FILES)

    def test_invalid_link(self):
        with self.assertRaises(PullRequestError) as caught:
            pr_review.fetch_review("https://example.com", gh=FakeGh())
        self.assertEqual(caught.exception.code, ErrorCode.PR_INVALID_LINK)


class TestRunGh(unittest.TestCase):
    def run_with(self, returncode=0, stdout="", stderr="", raises=None):
        def fake_run(command, **kwargs):
            self.command = command
            if raises is not None:
                raise raises
            return subprocess.CompletedProcess(command, returncode, stdout, stderr)

        with mock.patch.object(pr_review.subprocess, "run", fake_run):
            return pr_review.run_gh(["repos/a/b/pulls/1"], accept_raw=True)

    def test_success(self):
        self.assertEqual(self.run_with(stdout="{}"), "{}")
        self.assertEqual(self.command[:2], ["gh", "api"])
        self.assertIn("Accept: application/vnd.github.raw", self.command)

    def test_errors_never_carry_gh_output(self):
        cases = [
            (dict(raises=FileNotFoundError()), ErrorCode.PR_GH_MISSING),
            (dict(raises=subprocess.TimeoutExpired("gh", 1)), ErrorCode.PR_FETCH_FAILED),
            (dict(returncode=1, stderr="To get started with GitHub CLI, please run:  gh auth login"),
             ErrorCode.PR_GH_AUTH),
            (dict(returncode=1, stderr="gh: Not Found (HTTP 404) secret-org/secret-repo"),
             ErrorCode.PR_NOT_FOUND),
            (dict(returncode=1, stderr="boom secret-org"), ErrorCode.PR_FETCH_FAILED),
        ]
        for kwargs, code in cases:
            with self.subTest(code=code):
                with self.assertRaises(PullRequestError) as caught:
                    self.run_with(**kwargs)
                self.assertEqual(caught.exception.code, code)
                self.assertNotIn("secret", str(caught.exception))


class TestService(FakeProviderService):
    def test_pull_request_message_follows_the_ui_language(self):
        with mock.patch.object(pr_review, "run_gh", FakeGh()):
            english = self.service.pull_request(LINK, "en")
            spanish = self.service.pull_request(LINK, "es")
        from codeveil.i18n import load_language

        self.assertEqual(english["message"], load_language("en").t("prReview.request"))
        self.assertEqual(spanish["message"], load_language("es").t("prReview.request"))
        self.assertNotEqual(english["message"], spanish["message"])
        self.assertEqual(len(english["fragments"]), 3)
        self.assertEqual(english["files"], 4)

    def test_fix_before_takes_the_sent_lines_the_fix_replaces(self):
        from codeveil.ui_logic.attachments import fix_before, fix_range

        head = ("//@ai head, lines 1-2\npackage a\n\n"
                "//@ai head, lines 41-44\nfun stop() {\n    clear()\n    focus()\n}\n")
        fix = "//@ai head, lines 42-45\n    clear()\n}"
        self.assertEqual(fix_range(fix), (42, 45))
        # Only the sent lines of the range, after a marker with the range found.
        self.assertEqual(fix_before(head, fix), "//@ai head, lines 42-44\n    clear()\n    focus()\n}")
        self.assertEqual(fix_before(head, "# @ai head, lines 1-2\nx"), "")
        self.assertEqual(fix_before(head, "//@ai base, lines 41-44\nx"), "")
        self.assertEqual(fix_before(head, "//@ai head, lines 90-95\nx"), "")
        self.assertEqual(fix_before(head, "#@ai head, lines 1-1\nx"), "#@ai head, lines 1-1\npackage a")

    def test_request_asks_for_fixes_as_marked_file_blocks(self):
        """The AI answers each fix as a File: block whose first line is a
        head marker, which the app reads back like the pieces it sent."""
        from codeveil.chat.response import split_segments
        from codeveil.i18n import load_language
        from codeveil.ui_logic.attachments import _MARKER_RE

        for language in ("en", "es"):
            request = load_language(language).t("prReview.request")
            self.assertIn("File:", request)
            self.assertIn("//@ai head, lines 41-46", request)
        answer = ("- Line 42: magic number.\n\nFile: File1.kt\n```kotlin\n"
                  "//@ai head, lines 41-42\nval limit = MAX_ITEMS\n```\n")
        block = [s for s in split_segments(answer) if s["type"] == "code"][0]
        self.assertEqual(block["name"], "File1.kt")
        self.assertEqual(_MARKER_RE.match(block["code"]).groups(), ("41", "42"))


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestComposerFlow(BridgeMixin, FakeProviderService):
    def read_link(self, bridge, text):
        """Send with a link: the pull request is read; with skipped files
        nothing is sent until the user presses Send again."""
        bridge.text = text
        bridge.send()
        self.assertTrue(bridge.fetchingPr)
        self.assertFalse(bridge.canSend)
        self.assertFalse(bridge.inputEnabled)
        self.assertTrue(spin_until(lambda: not bridge.fetchingPr))

    def test_skipped_files_hold_the_send_until_send_is_pressed_again(self):
        bridge = self.make_bridge()
        attention = []
        bridge.skippedAttention.connect(lambda: attention.append(True))
        gh = FakeGh()
        with mock.patch.object(pr_review, "run_gh", gh):
            self.read_link(bridge, LINK)
            self.assertEqual(self.fake.received, [])
            self.assertEqual(attention, [True])
            self.assertIsNone(bridge.notice)
            self.assertEqual(self.app_state.contextTab, "files")
            self.assertTrue(self.app_state.panelOpen)
            self.assertEqual([(i["path"], i["reason"], i["why"]["key"]) for i in bridge.prSkipped], [
                ("scripts/deploy.py", "unsupported", "prReview.why.unsupported"),
                ("docs/logo.png", "binary", "prReview.why.binary")])
            # The box keeps what the user wrote, link included: the review
            # request only goes in what is sent.
            self.assertEqual(bridge.text, LINK)
            calls = len(gh.calls)
            bridge.send()
            chat_id, result = self.wait_finished()
        self.assertTrue(result["ok"], result)
        # The second Send does not read the pull request again.
        self.assertEqual(len(gh.calls), calls)
        self.assertEqual(bridge.prSkipped, [])
        raw = self.fake.received[0]["raw"]
        for secret in ("acme-bank", "payments-app", "acmebank", "TransferService",
                       "LimitChecker", "github.com", "/pull/42"):
            self.assertNotIn(secret, raw)
        self.assertIn("Review this pull request.", raw)
        self.assertIn("@ai base, lines 36-45", raw)
        self.assertIn("7 + 1500", raw)

    def test_nothing_skipped_sends_at_once(self):
        bridge = self.make_bridge()
        gh = FakeGh(files=[{"filename": "Other.kt", "status": "added",
                            "patch": "@@ -0,0 +1,1 @@\n"}],
                    contents={("Other.kt", HEAD_SHA): "class Other\n"})
        with mock.patch.object(pr_review, "run_gh", gh):
            bridge.text = LINK
            bridge.send()
            chat_id, result = self.wait_finished()
        self.assertTrue(result["ok"], result)
        self.assertEqual(bridge.prSkipped, [])

    def test_link_with_text_sends_both_and_the_chat_shows_the_text(self):
        bridge = self.make_bridge()
        gh = FakeGh()
        with mock.patch.object(pr_review, "run_gh", gh):
            self.read_link(bridge, "Focus on null handling " + LINK)
            bridge.send()
            chat_id, result = self.wait_finished()
        self.assertTrue(result["ok"], result)
        raw = self.fake.received[0]["raw"]
        self.assertIn("Focus on null handling", raw)
        self.assertIn("Review this pull request.", raw)
        self.assertNotIn("/pull/42", raw)
        turn = self.service.load_chat(result["chat_id"])["turns"][0]
        self.assertTrue(turn["pr_review"])
        self.assertEqual(turn["text"], "Focus on null handling")
        # The chat keeps the link to show it (it never went to the AI).
        self.assertEqual(turn["pr_link"], LINK)

    def test_sent_bubble_shows_one_row_per_file_and_counts_files(self):
        from codeveil.desktop.bridge.timeline import build_entries, load_view
        bridge = self.make_bridge()
        with mock.patch.object(pr_review, "run_gh", FakeGh()):
            self.read_link(bridge, "Focus " + LINK)
            bridge.send()
            chat_id, result = self.wait_finished()
        self.assertTrue(result["ok"], result)
        view = load_view(self.service, result["chat_id"])
        row = build_entries(view["chat"], view["fragments"])[0]
        self.assertEqual(row["prLink"], LINK)
        names = [f["name"] for f in row["files"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertLess(len(row["files"]), len(row["fragments"]))
        self.assertIn("M", [f["status"] for f in row["files"]])
        self.assertEqual(row["summary"], {"key": "timeline.prFiles",
                                          "params": {"count": len(row["files"])}})

    def test_a_link_that_is_not_a_pull_request_is_not_kept(self):
        from codeveil.chat.api import _pr_link
        self.assertEqual(_pr_link(LINK), LINK)
        self.assertEqual(_pr_link("https://example.com/x"), "")
        self.assertEqual(_pr_link(None), "")

    def test_note_and_link_sent_at_once_clear_the_box(self):
        bridge = self.make_bridge()
        with mock.patch.object(pr_review, "run_gh", FakeGh(files=[
                {"filename": "Other.kt", "status": "added", "patch": "@@ -0,0 +1,1 @@\n"}],
                contents={("Other.kt", HEAD_SHA): "class Other\n"})):
            self.read_link(bridge, "Focus " + LINK)
            # Nothing skipped: it is sent at once.
            chat_id, result = self.wait_finished()
        self.assertTrue(result["ok"], result)
        self.assertEqual(bridge.text, "")
        raw = self.fake.received[0]["raw"]
        self.assertIn("Focus", raw)
        self.assertNotIn("/pull/42", raw)

    def test_snapshot_adds_the_request_and_keeps_the_box(self):
        bridge = self.make_bridge()
        with mock.patch.object(pr_review, "run_gh", FakeGh()):
            self.read_link(bridge, "Focus on nulls " + LINK)
        self.assertEqual(bridge.text, "Focus on nulls " + LINK)
        bridge.text = "Check errors " + LINK + " please"
        snapshot = bridge._snapshot()
        self.assertEqual(snapshot["box_text"], "Check errors " + LINK + " please")
        self.assertEqual(snapshot["pr_review"], {"note": "Check errors please", "link": LINK})
        self.assertTrue(snapshot["message"].startswith("Check errors please\n\nReview this pull request."))
        self.assertNotIn("github.com", snapshot["message"])
        # Without the pull request pieces the box is a plain message again.
        bridge.clearAttachments()
        self.assertIsNone(bridge._snapshot()["pr_review"])

    def test_a_new_link_replaces_the_pieces_of_the_old_one(self):
        # Owner bug: after a pull request was read, pasting another link in
        # its place kept the old files. The new link is read and its
        # pieces replace the old ones; the same link is not read again.
        bridge = self.make_bridge()
        gh = FakeGh()
        with mock.patch.object(pr_review, "run_gh", gh):
            self.read_link(bridge, LINK)
            before = len(bridge._fragments)
            self.assertTrue(before)
            self.assertIsNone(bridge._pr_link())   # same link: nothing to read
            other = LINK.replace("/pull/42", "/pull/43")
            bridge.text = "Now this one " + other
            self.assertEqual(bridge._pr_link()[0], other)
            bridge.review()
            self.assertTrue(spin_until(lambda: not bridge.fetchingPr))
        self.assertTrue(any("/pulls/43" in call for call in gh.calls), gh.calls)
        self.assertEqual(len(bridge._fragments), before)
        self.assertEqual({f["pr_link"] for f in bridge._fragments}, {other})

    def test_pair_preview_gives_the_obfuscated_boxes_of_one_file(self):
        # The eye of a pull request file in the Files tab opens its window
        # on "How it will be sent": that file's boxes of a quiet preview.
        bridge = self.make_bridge()
        with mock.patch.object(pr_review, "run_gh", FakeGh()):
            self.read_link(bridge, LINK)
        items = bridge.attachments.items()
        both = next(i for i, item in enumerate(items) if item["sides"] == ["base", "head"])
        got = []
        bridge.pairPreviewReady.connect(lambda index, data: got.append((index, data)))
        bridge.pairPreview(both)
        self.assertTrue(spin_until(lambda: got, 5000))
        index, data = got[0]
        self.assertEqual(index, both)
        self.assertIsNone(data["error"])
        self.assertEqual(len(data["segments"]), 1)
        box = data["segments"][0]
        self.assertEqual(box["side"], "both")
        self.assertIn("@ai base", box["text"])
        self.assertNotIn("TransferService", box["text"])
        # The Review tab's file row finds the same file again (its window).
        self.assertEqual(bridge.fileIndex(box["real"], "\n".join(box["labels"])), both)
        self.assertEqual(bridge.fileIndex("Missing.kt", "head/x"), -1)

    def test_a_sent_pull_request_file_opens_both_sides(self):
        # After a send, a pull request file's blocks are found by its name
        # and labels, and loadPair gives both sides for the compare window.
        bridge = self.make_bridge()
        with mock.patch.object(pr_review, "run_gh", FakeGh()):
            self.read_link(bridge, LINK)
        items = bridge.attachments.items()
        both = next(i for i, item in enumerate(items) if item["sides"] == ["base", "head"])
        labels = [str(bridge._fragments[i].get("label")) for i in bridge._pair_indexes(both)]
        real = str(bridge._fragments[both].get("filename"))
        self.assertEqual(bridge.fileGroup(real, "\n".join(labels)), "pr")
        from codeveil.desktop.bridge.chats import ChatsBridge
        from codeveil.desktop.bridge.context import BridgeContext
        chats = ChatsBridge(BridgeContext(self.service, self.tasks, self.app_state, self.events))
        bridge.send()
        self.assertTrue(spin_until(lambda: chats.current.get("prFiles"), 8000))
        pair = chats.pairFor(real, "\n".join(labels))
        self.assertTrue(pair["baseId"] and pair["headId"])
        got = []
        chats.pairLoaded.connect(lambda key, data: got.append(data))
        chats.loadPair(pair["baseId"], pair["headId"])
        self.assertTrue(spin_until(lambda: got, 5000))
        version = got[0]["versions"][-1]
        self.assertTrue(version["base"]["code"] and version["head"]["code"])
        self.assertEqual(chats.blockGroup(real, "\n".join(labels)), "pr")

    def test_deleting_the_link_removes_its_pieces(self):
        # Owner bug: after the files of a pull request were read, deleting
        # the link and sending still sent them. They go with the link.
        bridge = self.make_bridge()
        with mock.patch.object(pr_review, "run_gh", FakeGh()):
            self.read_link(bridge, "Focus " + LINK)
        self.assertTrue(any(f.get("pr_link") for f in bridge._fragments))
        bridge.text = "Focus " + LINK + " on nulls"      # the link is still there
        self.assertTrue(any(f.get("pr_link") for f in bridge._fragments))
        bridge.text = "Focus on nulls"
        self.assertFalse(any(f.get("pr_link") for f in bridge._fragments))
        self.assertIsNone(bridge._snapshot()["pr_review"])

    def test_files_tab_shows_one_row_per_changed_file(self):
        bridge = self.make_bridge()
        with mock.patch.object(pr_review, "run_gh", FakeGh()):
            self.read_link(bridge, LINK)
        items = bridge.attachments.items()
        pairs = {item["pair"] for item in items}
        self.assertEqual(bridge.attachments.shownCount, len(pairs))
        self.assertLess(bridge.attachments.shownCount, bridge.attachments.count)
        self.assertEqual(bridge.attachments.groupCounts["pr"], len(pairs))
        both = next(i for i, item in enumerate(items) if item["sides"] == ["base", "head"])
        data = bridge.pairData(both)
        self.assertTrue(data["base"] and data["head"])
        # Changes and side by side come from the patch GitHub gave.
        self.assertTrue(data["patch"].startswith("@@"))
        lines = bridge.pairLines(data)
        self.assertTrue(any(line["kind"] == "removed" and line["old"] for line in lines))
        self.assertTrue(any(line["kind"] == "added" and line["new"] for line in lines))
        self.assertEqual(lines[0]["kind"], "marker")
        rows = bridge.pairSplit(data)
        self.assertTrue(any(row["left"]["kind"] == "removed" and row["right"]["kind"] == "added"
                            for row in rows))
        self.assertTrue(all(set(row) == {"left", "right"} for row in rows))
        before = bridge.attachments.count
        bridge.removePair(both)
        self.assertEqual(bridge.attachments.count, before - 2)

    def test_link_only_shows_an_empty_note(self):
        bridge = self.make_bridge()
        with mock.patch.object(pr_review, "run_gh", FakeGh()):
            self.read_link(bridge, LINK)
            bridge.send()
            chat_id, result = self.wait_finished()
        self.assertTrue(result["ok"], result)
        turn = self.service.load_chat(result["chat_id"])["turns"][0]
        self.assertTrue(turn["pr_review"])
        self.assertEqual(turn["text"], "")

    def test_gh_error_keeps_the_link_and_shows_it(self):
        bridge = self.make_bridge()
        failing = FakeGh(fail=PullRequestError(ErrorCode.PR_GH_MISSING, "no gh"))
        with mock.patch.object(pr_review, "run_gh", failing):
            bridge.text = LINK
            bridge.send()
            self.assertTrue(spin_until(lambda: not bridge.fetchingPr))
        self.assertEqual(bridge.error["key"], "errors.pr_gh_missing")
        self.assertEqual(bridge.text, LINK)
        self.assertEqual(self.fake.received, [])
        self.assertTrue(bridge.canSend)

    def test_link_with_attachments_is_plain_text(self):
        bridge = self.make_bridge()
        bridge.saveSnippet(-1, "A", "kotlin", "", True, "class A", "", "")
        self.assertIsNone(bridge._pr_link())
        bridge.text = "look at " + LINK
        self.assertIsNone(bridge._pr_link())
        bridge.removeAttachment(0)
        self.assertEqual(bridge._pr_link(), (LINK, "look at"))


class TestGhExecutable(unittest.TestCase):
    """A GUI app on macOS gets a PATH without Homebrew or MacPorts."""

    def find(self, platform, on_path, existing):
        def is_file(path):
            return path in existing

        with mock.patch.object(pr_review.sys, "platform", platform), \
                mock.patch.object(pr_review.shutil, "which",
                                  return_value="/x/gh" if on_path else None), \
                mock.patch.object(pr_review.os.path, "isfile", is_file), \
                mock.patch.object(pr_review.os, "access", return_value=True):
            return pr_review.gh_executable()

    def test_on_path(self):
        self.assertEqual(self.find("darwin", True, set()), "gh")

    def test_homebrew_outside_path(self):
        self.assertEqual(self.find("darwin", False, {"/opt/homebrew/bin/gh"}),
                         "/opt/homebrew/bin/gh")
        self.assertEqual(self.find("darwin", False, {"/usr/local/bin/gh", "/opt/local/bin/gh"}),
                         "/usr/local/bin/gh")

    def test_not_installed(self):
        self.assertEqual(self.find("darwin", False, set()), "gh")

    def test_windows_only_uses_path(self):
        self.assertEqual(self.find("win32", False, {"/usr/local/bin/gh"}), "gh")

    def test_run_gh_uses_the_found_path(self):
        completed = mock.Mock(returncode=0, stdout="{}", stderr="")
        with mock.patch.object(pr_review, "gh_executable", return_value="/opt/homebrew/bin/gh"), \
                mock.patch.object(pr_review.subprocess, "run", return_value=completed) as run:
            pr_review.run_gh(["repos/o/r/pulls/1"])
        self.assertEqual(run.call_args.args[0][:2], ["/opt/homebrew/bin/gh", "api"])


class TestRunGhProcess(unittest.TestCase):
    """gh runs without a console window on Windows and without stdin."""

    def run_with(self, platform):
        completed = mock.Mock(returncode=0, stdout="{}", stderr="")
        with mock.patch.object(pr_review.sys, "platform", platform), \
                mock.patch.object(pr_review.subprocess, "run", return_value=completed) as run:
            self.assertEqual(pr_review.run_gh(["repos/o/r/pulls/1"]), "{}")
        return run.call_args.kwargs

    def test_windows_hides_the_console(self):
        kwargs = self.run_with("win32")
        self.assertEqual(kwargs["creationflags"], 0x08000000)
        self.assertIs(kwargs["stdin"], pr_review.subprocess.DEVNULL)

    def test_other_platforms_pass_no_flags(self):
        kwargs = self.run_with("linux")
        self.assertNotIn("creationflags", kwargs)
        self.assertIs(kwargs["stdin"], pr_review.subprocess.DEVNULL)


# Edge cases of a pull request, checked on what would really be sent (the
# preview of the snippets). All names, paths and values are made up.
SECRET_KEY = "FAKE-acmebank-api-key-0000"
SECRET_PASSWORD = "NotARealAcmePassword1"
SECRET_HOST = "db.acmebank.internal"
SECRET_COMMENT = "deploy token acmebank-ops-not-real"


def _kotlin(name: str, body: str) -> str:
    return "package com.acmebank.payroll\n\nclass %s {\n%s}\n" % (name, body)


def _line_of(text: str, needle: str) -> int:
    return next(n for n, line in enumerate(text.splitlines(), 1) if needle in line)


class TestPullRequestEdgeCases(FakeProviderService):
    def sent(self, files, contents):
        """(review, text of the user message that would be sent)."""
        review = pr_review.fetch_review(LINK, gh=FakeGh(files=files, contents=contents))
        chat = self.create_chat()
        result = self.call(self.service.preview, chat["id"],
                           {"message": "review", "fragments": review.fragments})
        self.assertTrue(result["ok"], result)
        return review, result["messages"][-1]["content"]

    def assertNothingSensitive(self, text, *extra):
        for word in ("acmebank", "AcmeBank", "payroll", "Payroll", "Salary", "salary",
                     "src/", "base/", "head/") + extra:
            self.assertNotIn(word, text)

    def test_renamed_file_sends_neither_name(self):
        body = "".join("    val step%d = %d\n" % (n, n) for n in range(1, 6))
        old = _kotlin("AcmeBankPayroll", body + "    fun fee() = 3\n")
        new = old.replace("fee() = 3", "fee() = 7")
        line = _line_of(new, "fun fee")
        files = [{"filename": "src/acmebank/payroll/AcmeBankPayrollV2.kt",
                  "previous_filename": "src/acmebank/payroll/AcmeBankPayroll.kt",
                  "status": "renamed", "patch": "@@ -%d +%d @@\n" % (line, line)}]
        contents = {("src/acmebank/payroll/AcmeBankPayroll.kt", MERGE_BASE): old,
                    ("src/acmebank/payroll/AcmeBankPayrollV2.kt", HEAD_SHA): new}
        review, text = self.sent(files, contents)
        self.assertEqual([f["filename"] for f in review.fragments],
                         ["AcmeBankPayroll.kt", "AcmeBankPayrollV2.kt"])
        self.assertIn("fn1() = 3", text)
        self.assertIn("fn1() = 7", text)
        self.assertNothingSensitive(text, "V2")

    def test_rename_from_an_unsupported_name_never_sends_the_old_content(self):
        old = "DB_PASSWORD=%s\nDB_HOST=%s\n" % (SECRET_PASSWORD, SECRET_HOST)
        new = _kotlin("Settings", '    val host = "%s"\n' % SECRET_HOST)
        files = [{"filename": "config/Settings.kt", "previous_filename": "config/settings.env",
                  "status": "renamed", "patch": "@@ -1,2 +1,4 @@\n"}]
        contents = {("config/settings.env", MERGE_BASE): old,
                    ("config/Settings.kt", HEAD_SHA): new}
        review, text = self.sent(files, contents)
        self.assertEqual([(f["filename"], f["label"]) for f in review.fragments],
                         [("Settings.kt", "head/config")])
        self.assertEqual(review.skipped,
                         [{"path": "config/settings.env", "reason": pr_review.SKIP_UNSUPPORTED}])
        self.assertNothingSensitive(text, SECRET_PASSWORD, SECRET_HOST, "DB_PASSWORD", ".env")

    def test_rename_to_another_language_reads_the_base_with_the_old_one(self):
        files = [{"filename": "res/limits.xml", "previous_filename": "res/Limits.kt",
                  "status": "renamed", "patch": "@@ -1,3 +1,3 @@\n"}]
        contents = {("res/Limits.kt", MERGE_BASE): _kotlin("Limits", "    val max = 9\n"),
                    ("res/limits.xml", HEAD_SHA):
                    '<resources>\n  <integer name="max">9</integer>\n</resources>\n'}
        review, text = self.sent(files, contents)
        base, head = review.fragments
        self.assertTrue(base["code"].startswith("//@ai base"))
        self.assertTrue(head["code"].startswith("<!--@ai head"))
        self.assertNothingSensitive(text)

    def test_rename_to_an_unsupported_name_sends_nothing_of_the_file(self):
        files = [{"filename": "notes/payroll.txt", "previous_filename": "notes/Payroll.kt",
                  "status": "renamed", "patch": "@@ -1 +1 @@\n"},
                 {"filename": "Other.kt", "status": "added", "patch": "@@ -0,0 +1,3 @@\n"}]
        contents = {("notes/Payroll.kt", MERGE_BASE): _kotlin("Payroll", "    val pin = 1\n"),
                    ("Other.kt", HEAD_SHA): "class Other\n"}
        review, text = self.sent(files, contents)
        self.assertEqual(review.skipped,
                         [{"path": "notes/payroll.txt", "reason": pr_review.SKIP_UNSUPPORTED}])
        self.assertNotIn("pin", text)
        self.assertNothingSensitive(text)

    def test_deleted_file_is_never_sent(self):
        files = [{"filename": "src/acmebank/SalaryExport.kt", "status": "removed",
                  "patch": "@@ -1,5 +0,0 @@\n"},
                 {"filename": "Other.kt", "status": "added", "patch": "@@ -0,0 +1,1 @@\n"}]
        contents = {("src/acmebank/SalaryExport.kt", MERGE_BASE):
                    _kotlin("SalaryExport", '    val url = "%s"\n' % SECRET_HOST),
                    ("Other.kt", HEAD_SHA): "class Other\n"}
        review, text = self.sent(files, contents)
        self.assertEqual(review.skipped, [{"path": "src/acmebank/SalaryExport.kt",
                                           "reason": pr_review.SKIP_REMOVED}])
        self.assertNotIn("@ai base", text)
        self.assertNothingSensitive(text, SECRET_HOST)

    def test_binary_files_are_never_sent(self):
        # GitHub gives no patch for a binary file, whatever its extension.
        files = [{"filename": "res/acmebank_logo.png", "status": "added"},
                 {"filename": "libs/acmebank-sdk.jar", "status": "modified"},
                 {"filename": "res/raw/AcmeBankKeys.kt", "status": "modified"},
                 {"filename": "Other.kt", "status": "added", "patch": "@@ -0,0 +1,1 @@\n"}]
        gh = FakeGh(files=files, contents={("Other.kt", HEAD_SHA): "class Other\n"})
        review = pr_review.fetch_review(LINK, gh=gh)
        self.assertEqual(review.skipped, [
            {"path": "res/acmebank_logo.png", "reason": pr_review.SKIP_BINARY},
            {"path": "libs/acmebank-sdk.jar", "reason": pr_review.SKIP_BINARY},
            {"path": "res/raw/AcmeBankKeys.kt", "reason": pr_review.SKIP_NO_DIFF}])
        # Their content is not even downloaded.
        self.assertFalse([c for c in gh.calls if "/contents/" in c and "Other.kt" not in c])

    def test_binary_extension_with_a_patch_is_unsupported(self):
        # An SVG has a text diff: it is skipped for its language, not as binary.
        files = [{"filename": "res/icon.svg", "status": "modified", "patch": "@@ -1 +1 @@\n",
                  "additions": 1, "deletions": 1, "changes": 2},
                 {"filename": "Other.kt", "status": "added", "patch": "@@ -0,0 +1,1 @@\n"}]
        gh = FakeGh(files=files, contents={("Other.kt", HEAD_SHA): "class Other\n"})
        review = pr_review.fetch_review(LINK, gh=gh)
        self.assertEqual(review.skipped,
                         [{"path": "res/icon.svg", "reason": pr_review.SKIP_UNSUPPORTED}])

    def test_diff_too_large_for_github_is_too_large(self):
        # GitHub leaves the patch out of a diff too large to show, but still
        # counts its changed lines: that is a size problem, not "no diff".
        files = [{"filename": "gen/GeneratedCatalog.kt", "status": "added",
                  "additions": 1803, "deletions": 0, "changes": 1803},
                 {"filename": "gen/Empty.kt", "status": "added",
                  "additions": 0, "deletions": 0, "changes": 0},
                 {"filename": "Other.kt", "status": "added", "patch": "@@ -0,0 +1,1 @@\n"}]
        gh = FakeGh(files=files, contents={("Other.kt", HEAD_SHA): "class Other\n"})
        review = pr_review.fetch_review(LINK, gh=gh)
        self.assertEqual(review.skipped, [
            {"path": "gen/GeneratedCatalog.kt", "reason": pr_review.SKIP_TOO_LARGE},
            {"path": "gen/Empty.kt", "reason": pr_review.SKIP_NO_DIFF}])
        self.assertFalse([c for c in gh.calls if "/contents/" in c and "Other.kt" not in c])

    def test_several_languages_each_with_its_own_lexer(self):
        files = [{"filename": name, "status": "modified", "patch": "@@ -2 +2 @@\n"}
                 for name in ("a/AcmeBankA.kt", "b/AcmeBankB.swift", "c/AcmeBankC.java",
                              "res/values/acmebank_strings.xml", "build.gradle.kts",
                              "tools/acmebank_deploy.py", "web/acmebank.ts")]
        pairs = {
            "a/AcmeBankA.kt": ("class AcmeBankA {\n  val a = 1\n}\n", "val a = 2"),
            "b/AcmeBankB.swift": ("struct AcmeBankB {\n  let a = 1\n}\n", "let a = 2"),
            "c/AcmeBankC.java": ("class AcmeBankC {\n  int a = 1;\n}\n", "int a = 2;"),
            "res/values/acmebank_strings.xml": (
                '<resources>\n  <string name="acmebank_title">AcmeBank payroll</string>\n'
                '</resources>\n', '<string name="acmebank_title">AcmeBank payroll 2</string>'),
            "build.gradle.kts": ('dependencies {\n  implementation("com.acmebank:payroll:1.0")\n}\n',
                                 'implementation("com.acmebank:payroll:1.1")'),
        }
        contents = {}
        for path, (base, changed) in pairs.items():
            lines = base.splitlines()
            lines[1] = "  " + changed
            contents[(path, MERGE_BASE)] = base
            contents[(path, HEAD_SHA)] = "\n".join(lines) + "\n"
        review, text = self.sent(files, contents)
        self.assertEqual(len(review.fragments), 10)
        self.assertEqual(sorted(s["path"] for s in review.skipped),
                         ["tools/acmebank_deploy.py", "web/acmebank.ts"])
        for tag in ("```kotlin", "```swift", "```java", "```xml"):
            self.assertIn(tag, text)
        self.assertIn("<!--@ai head, lines 1-3 -->", text)
        self.assertNothingSensitive(text, "AcmeBank", "deploy")

    def test_secrets_in_unchanged_context_lines_are_not_sent(self):
        body = ('    private val apiKey = "%s"\n'
                '    val password = "%s"\n'
                '    // %s\n'
                '    val jdbc = "jdbc:postgresql://%s:5432/payroll"\n'
                % (SECRET_KEY, SECRET_PASSWORD, SECRET_COMMENT, SECRET_HOST))
        old = _kotlin("AcmeBankPayroll", body + "    fun fee() = 3\n")
        new = old.replace("fee() = 3", "fee() = 7")
        line = _line_of(new, "fun fee")
        files = [{"filename": "AcmeBankPayroll.kt", "status": "modified",
                  "patch": "@@ -%d +%d @@\n" % (line, line)}]
        contents = {("AcmeBankPayroll.kt", MERGE_BASE): old,
                    ("AcmeBankPayroll.kt", HEAD_SHA): new}
        review, text = self.sent(files, contents)
        # The secrets are inside the context sent around the change...
        self.assertIn(SECRET_KEY, review.fragments[0]["code"])
        self.assertIn(SECRET_COMMENT, review.fragments[1]["code"])
        # ...but none of them travels.
        self.assertIn("fn1() = 7", text)
        self.assertNothingSensitive(text, SECRET_KEY, SECRET_PASSWORD, SECRET_HOST,
                                    SECRET_COMMENT, "jdbc", "apiKey", "password")

    def test_sensitive_file_names_and_folders_are_not_sent(self):
        names = ["src/acmebank/payroll/AcmeBankPayroll.kt",
                 "src/acmebank/payroll/acmebank-salary-rules.kt",
                 "src/acmebank/payroll/acmebank.payroll.secrets.kt",
                 "src/acmebank/payroll/ACMEBANK_SALARY_KEYS.kt",
                 "src/acmebank/payroll/AcmeBankPayrollTest.kt",
                 "ios/AcmeBank/SalaryViewController.swift",
                 "res/values/acmebank_salary_strings.xml"]
        files = [{"filename": name, "status": "added", "patch": "@@ -0,0 +1,1 @@\n"}
                 for name in names]
        contents = {(name, HEAD_SHA): ("<resources/>\n" if name.endswith(".xml")
                                       else "class Holder\n")
                    for name in names}
        review, text = self.sent(files, contents)
        self.assertEqual(len(review.fragments), len(names))
        self.assertNothingSensitive(text, "ACME", "acme", "SALARY", "secrets", "Test",
                                    "ViewController", "ios/", "res/")
        # Each file still travels under an alias with its extension.
        self.assertEqual(text.count("File: "), len(names))
        self.assertIn(".swift\n", text)
        self.assertIn(".xml\n", text)


if __name__ == "__main__":
    unittest.main()



class TestPreviewLayout(FakeProviderService):
    """The preview splits the message: the user's words, the review
    request and one part per file, joined exactly as they travel."""

    def test_pull_request_parts(self):
        review = pr_review.fetch_review(LINK, gh=FakeGh())
        chat = self.create_chat()
        request = "Review this pull request. Point out basic problems."
        result = self.call(self.service.preview, chat["id"], {
            "message": "Focus on nulls\n\n" + request, "fragments": review.fragments,
            "pr_review": {"note": "Focus on nulls"}})
        layout = result["layout"]
        kinds = [part["kind"] for part in layout]
        self.assertEqual(kinds[:3], ["goal", "text", "pr"])
        self.assertEqual(layout[1]["text"], "Focus on nulls")
        self.assertEqual(layout[2]["text"], request)
        files = [part for part in layout if part["kind"] == "file"]
        self.assertEqual(len(files), len(review.fragments))
        self.assertEqual([(f["real"], f["label"]) for f in files],
                         [(f["filename"], f["label"]) for f in review.fragments])
        self.assertTrue(all(f["alias"] != f["real"] for f in files))
        # Joined, the parts are exactly the message that travels.
        self.assertEqual("\n\n".join(part["text"] for part in layout),
                         result["messages"][-1]["content"])

    def test_patch_never_travels(self):
        # The GitHub patch stays on the fragments for the compare dialog
        # only: the message that travels has the obfuscated pieces.
        review = pr_review.fetch_review(LINK, gh=FakeGh())
        self.assertTrue(all(f["patch"] for f in review.fragments))
        chat = self.create_chat()
        result = self.call(self.service.preview, chat["id"], {
            "message": "n\n\nReview this.", "fragments": review.fragments,
            "pr_review": {"note": "n"}})
        sent = result["messages"][-1]["content"]
        self.assertNotIn("@@ -44", sent)
        self.assertNotIn("TransferService", sent)

    def test_one_box_per_changed_file(self):
        # The before and after parts of a modified file share one box, its
        # text both parts as they travel; a new file has its own box.
        from codeveil.desktop.bridge.review import shape_segments
        review = pr_review.fetch_review(LINK, gh=FakeGh())
        chat = self.create_chat()
        result = self.call(self.service.preview, chat["id"], {
            "message": "n\n\nReview this.", "fragments": review.fragments,
            "pr_review": {"note": "n"}})
        files = [s for s in shape_segments(result) if s["key"].startswith("file:")]
        self.assertEqual([(f["real"], f["sideKey"]) for f in files], [
            ("TransferService.kt", "context.sideChanged"), ("LimitChecker.kt", "context.sideAdded")])
        parts = [p["text"] for p in result["layout"] if p["kind"] == "file"]
        self.assertIn("@ai base", files[0]["text"])
        self.assertIn("@ai head", files[0]["text"])
        self.assertEqual(len(parts), 3)
        # Each side alone, at its place in the shared text, for the box's
        # Before / After / Side by side switch.
        base, head = files[0]["sideTexts"]
        self.assertEqual((base["side"], head["side"]), ("base", "head"))
        for side in (base, head):
            start = side["start"]
            self.assertEqual(files[0]["text"][start:start + len(side["text"])], side["text"])
        self.assertIn("@ai base", base["text"])
        self.assertNotIn("@ai head", base["text"])
        self.assertIn("@ai head", head["text"])
        self.assertEqual(files[1]["sideTexts"], [])
        # The Files tab eye on either side opens the shared box.
        label = review.fragments[1]["label"]
        focused = shape_segments(result, focus=[["TransferService.kt", label]])
        self.assertTrue(next(s for s in focused if s["key"] == files[0]["key"])["open"])

    def test_plain_message_has_no_request_part(self):
        chat = self.create_chat()
        result = self.call(self.service.preview, chat["id"], {"message": "a\n\nb"})
        self.assertEqual([part["kind"] for part in result["layout"]], ["goal", "text"])

    def test_last_sent_keeps_the_parts(self):
        review = pr_review.fetch_review(LINK, gh=FakeGh())
        chat = self.create_chat()
        sent = self.call(self.service.send, chat["id"], {
            "message": "Note\n\nReview this pull request.", "fragments": review.fragments,
            "pr_review": {"note": "Note"}})
        self.assertTrue(sent["ok"], sent)
        last = self.service.last_sent(chat["id"])
        kinds = [part["kind"] for part in last["layout"]]
        self.assertEqual(kinds[:3], ["goal", "text", "pr"])
        self.assertEqual("\n\n".join(part["text"] for part in last["layout"]), last["text"])


class TestPatchViews(unittest.TestCase):
    """The compare dialog shows the GitHub patch as is: unified with line
    numbers, or side by side with a removed run facing the added run."""

    PATCH = ("@@ -3,4 +3,4 @@ class A {\n"
             " keep\n-old one\n-old two\n+new one\n context\n"
             "\\ No newline at end of file\n")

    def test_unified(self):
        from codeveil.ui_logic.attachments import patch_lines
        lines = patch_lines(self.PATCH)
        self.assertEqual([(l["kind"], l["old"], l["new"]) for l in lines], [
            ("marker", 0, 0), ("same", 3, 3), ("removed", 4, 0), ("removed", 5, 0),
            ("added", 0, 4), ("same", 6, 5)])
        self.assertEqual(lines[2]["text"], "- old one")

    def test_side_by_side(self):
        from codeveil.ui_logic.attachments import patch_split
        rows = patch_split(self.PATCH)
        cells = [((r["left"]["kind"], r["left"]["num"]), (r["right"]["kind"], r["right"]["num"]))
                 for r in rows]
        self.assertEqual(cells, [
            (("marker", 0), ("marker", 0)), (("same", 3), ("same", 3)),
            (("removed", 4), ("added", 4)), (("removed", 5), ("empty", 0)),
            (("same", 6), ("same", 5))])
        self.assertEqual(rows[2]["left"]["text"], "old one")

    def test_sent_markers_become_dividers_in_obfuscated_views(self):
        # Owner: the obfuscated views showed "//@ai head, lines 70-93" as a
        # line of code; it is now the same divider as GitHub's hunks, with
        # the unchanged lines between two pieces.
        from codeveil.ui_logic.attachments import pair_diff, pair_split
        base = ("//@ai base, lines 1-2\nimport a;\nclass A {\n"
                "//@ai base, lines 70-71\n  void f() {\n    old();\n")
        head = ("//@ai head, lines 1-2\nimport a;\nclass A {\n"
                "//@ai head, lines 71-73\n  void f() {\n    one();\n    two();\n")
        markers = [l for l in pair_diff(base, head) if l["kind"] == "marker"]
        self.assertEqual([(m["text"], m["skipped"]) for m in markers],
                         [("lines 71-73", 68)])
        self.assertFalse(any("@ai" in l["text"] for l in pair_diff(base, head)))
        rows = [r for r in pair_split(base, head) if r["left"]["kind"] == "marker"]
        self.assertEqual([r["left"]["skipped"] for r in rows], [68])
        self.assertTrue(all(r["left"] is r["right"] for r in rows))

    def test_views_carry_the_files_own_line_numbers(self):
        # Owner: every view shows line numbers, the file's own ones (they
        # jump after a divider), the same in Original and Obfuscated.
        from codeveil.ui_logic.attachments import line_numbers, pair_diff, pair_split
        head = "//@ai head, lines 1-2\na\nb\n//@ai head, lines 40-41\nc\nd\n"
        base = "//@ai base, lines 1-2\na\nb\n//@ai base, lines 40-40\nc\n"
        self.assertEqual(line_numbers(head), [0, 1, 2, 0, 40, 41, 0])
        self.assertEqual(line_numbers("x\ny"), [1, 2])
        rows = [(l["old"], l["new"]) for l in pair_diff(base, head) if l["kind"] != "marker"]
        self.assertEqual(rows, [(1, 1), (2, 2), (40, 40), (0, 41)])
        split = [(r["left"]["num"], r["right"]["num"]) for r in pair_split(base, head)
                 if r["left"]["kind"] != "marker"]
        self.assertEqual(split, [(1, 1), (2, 2), (40, 40), (0, 41)])

    def test_a_marker_on_one_side_only_is_one_divider(self):
        from codeveil.ui_logic.attachments import pair_split
        rows = pair_split("a\nb\n", "a\n//@ai head, lines 9-9\nc\n")
        kinds = [(r["left"]["kind"], r["right"]["kind"]) for r in rows]
        self.assertIn(("marker", "marker"), kinds)
        self.assertEqual(sum(1 for k in kinds if k == ("marker", "marker")), 1)

    def test_hunk_markers_say_how_many_lines_they_skip(self):
        # Owner: two hunks of one file (line 223, then 515) looked like one
        # piece; each marker says how many unchanged lines it hides and the
        # code GitHub names after the @@, for a divider in the window.
        from codeveil.ui_logic.attachments import patch_lines, patch_split
        patch = ("@@ -220,4 +220,4 @@ class A {\n a\n-b\n+B\n c\n d\n"
                 "@@ -512,3 +512,4 @@ void run() {\n x\n+y\n z\n")
        markers = [l for l in patch_lines(patch) if l["kind"] == "marker"]
        self.assertEqual([(m["skipped"], m["context"]) for m in markers],
                         [(219, "class A {"), (288, "void run() {")])
        split = [r["left"] for r in patch_split(patch) if r["left"]["kind"] == "marker"]
        self.assertEqual([c["skipped"] for c in split], [219, 288])
        # A hunk right at the top skips nothing.
        self.assertEqual(patch_lines("@@ -1,2 +1,2 @@\n-a\n+b\n")[0]["skipped"], 0)


class TestHeaderWordingIsNotALeak(FakeProviderService):
    """A word of the user's message that is also a project name (here the
    package segment "example") and shows up only in the header's own
    wording ("for example") is not a leak; in the message it still is."""

    CODE = "package com.example.books\nclass Shelf {\n    val host = \"build.internal.example.net\"\n}\n"

    def preview(self, message):
        chat = self.create_chat()
        return self.call(self.service.preview, chat["id"], {
            "message": message, "fragments": [{"filename": "Shelf.kt", "label": "", "code": self.CODE}]})

    def test_replaced_host_and_email_are_not_leaks(self):
        for message in ("The server is build.internal.example.net", "Tell ana@example.org"):
            with self.subTest(message=message):
                result = self.preview(message)
                self.assertTrue(result["ok"], result)
                self.assertNotIn("example", result["messages"][-1]["content"].split("\n\n", 1)[-1])

    def test_the_word_kept_in_the_message_is_still_a_leak(self):
        from codeveil.core.report import MSG_NAME
        from codeveil.chat.turns import _scan_written_text
        from codeveil.core.textproc import Report

        class Work:
            goal = ""
            turns = []
            terms = []

            class mapping:
                @staticmethod
                def alias_of(word):
                    return "pkg1" if word == "example" else None
        report = Report()
        header = "Every new name starts with NEW_ (for example NEW_x)."
        _scan_written_text(header + "\n\nsee example", Work, "see example", report, Report(),
                           header=header, header_template=header)
        self.assertIn(MSG_NAME, report.errors)
        report = Report()
        _scan_written_text(header + "\n\nsee pkg1", Work, "see example", report, Report(),
                           header=header, header_template=header)
        self.assertNotIn(MSG_NAME, report.errors)


class TestStandardXmlFileNames(FakeProviderService):
    """Owner (2026-12-18): a pull request's strings.xml travelled as
    prop83.xml because the word "strings" was also a project name. Android's
    standard values files keep their name, as the XML block itself does."""

    KOTLIN = "package com.example.books\nclass Shelf {\n    val strings = listOf(\"a\")\n}\n"
    XML = '<resources>\n    <string name="shelf_title">Shelf</string>\n</resources>\n'

    def test_strings_xml_keeps_its_name(self):
        chat = self.create_chat()
        result = self.call(self.service.preview, chat["id"], {
            "message": "Review this", "fragments": [
                {"filename": "Shelf.kt", "label": "", "code": self.KOTLIN},
                {"filename": "strings.xml", "label": "", "code": self.XML}]})
        self.assertTrue(result["ok"], result)
        aliases = {p.get("real"): p.get("alias") for p in result["layout"] if p.get("kind") == "file"}
        self.assertEqual(aliases["strings.xml"], "strings.xml")
        self.assertNotEqual(aliases["Shelf.kt"], "Shelf.kt")


class TestAnswerBlockNames(unittest.TestCase):
    """An answer's block for a pull request file shows the file's folder,
    without the base/ or head/ side in front."""

    def test_pull_request_side_is_left_out_of_the_name(self):
        from types import SimpleNamespace

        from codeveil.chat.chats import BlockRecord
        from codeveil.chat.response import block_display_names

        chat = SimpleNamespace(blocks=[
            BlockRecord("b1", "Search.java", label="head/app/ui", file_alias="Cls1.java"),
            BlockRecord("b2", "Search.java", label="base/app/ui", file_alias="Cls1.java #2"),
            BlockRecord("b3", "Notes.kt", label="head/docs", file_alias="Cls2.kt", source="/x/head/docs/Notes.kt"),
        ])
        self.assertEqual(block_display_names(chat), {
            "Cls1.java": "app/ui/Search.java", "Cls1.java #2": "app/ui/Search.java",
            # A folder of the user's own that happens to be called head stays.
            "Cls2.kt": "head/docs/Notes.kt"})
