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
    BridgeMixin = object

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
        if path == "repos/acme-bank/payments-app/pulls/42":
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
            {"path": "docs/logo.png", "reason": pr_review.SKIP_UNSUPPORTED}])
        # The base side is read at the merge base, the head side at the head.
        self.assertIn("repos/acme-bank/payments-app/compare/%s...%s" % (BASE_SHA, HEAD_SHA),
                      gh.calls)

    def test_removed_file_has_only_a_base(self):
        gh = FakeGh(files=[{"filename": "A.kt", "status": "removed",
                            "patch": "@@ -1,3 +0,0 @@\n"}],
                    contents={("A.kt", MERGE_BASE): NEW_FILE})
        review = pr_review.fetch_review(LINK, gh=gh)
        self.assertEqual([f["label"] for f in review.fragments], ["base"])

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


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestComposerFlow(BridgeMixin, FakeProviderService):
    def test_link_is_read_then_sent_obfuscated(self):
        bridge = self.make_bridge()
        gh = FakeGh()
        with mock.patch.object(pr_review, "run_gh", gh):
            bridge.text = LINK
            bridge.send()
            self.assertTrue(bridge.fetchingPr)
            self.assertFalse(bridge.canSend)
            self.assertFalse(bridge.inputEnabled)
            chat_id, result = self.wait_finished()
        self.assertTrue(result["ok"], result)
        self.assertFalse(bridge.fetchingPr)
        self.assertEqual(bridge.notice["key"], "prReview.skipped")
        self.assertEqual(bridge.notice["params"]["count"], 2)
        raw = self.fake.received[0]["raw"]
        for secret in ("acme-bank", "payments-app", "acmebank", "TransferService",
                       "LimitChecker", "github.com", "/pull/42"):
            self.assertNotIn(secret, raw)
        self.assertIn("Review this pull request.", raw)
        self.assertIn("@ai base, lines 36-45", raw)
        self.assertIn("7 + 1500", raw)

    def test_link_with_text_sends_both_and_the_chat_shows_the_text(self):
        bridge = self.make_bridge()
        gh = FakeGh()
        with mock.patch.object(pr_review, "run_gh", gh):
            bridge.text = "Focus on null handling " + LINK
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

    def test_link_only_shows_an_empty_note(self):
        bridge = self.make_bridge()
        with mock.patch.object(pr_review, "run_gh", FakeGh()):
            bridge.text = LINK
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


if __name__ == "__main__":
    unittest.main()


class TestRunGh(unittest.TestCase):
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
