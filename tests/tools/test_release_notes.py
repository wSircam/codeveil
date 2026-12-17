"""tools/release_notes.py: feature branch pull requests in the release notes."""
from __future__ import annotations

import importlib.util
import os
import unittest
from repo_paths import REPO_ROOT

TOOL = os.path.join(REPO_ROOT, "tools", "release_notes.py")


def load():
    spec = importlib.util.spec_from_file_location("release_notes", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


NOTES = """## What's Changed
* CI tweak by @someone in https://github.com/acme/app/pull/53
* Big batch by @someone in https://github.com/acme/app/pull/41


**Full Changelog**: https://github.com/acme/app/compare/v0.1.3...v0.1.4
"""


def pr(number, title, base, merged_at):
    return {"number": number, "title": title, "base": {"ref": base}, "merged_at": merged_at}


class ReleaseNotesTest(unittest.TestCase):
    def setUp(self):
        self.tool = load()

    def test_pull_requests_are_read_once_in_order(self):
        self.assertEqual(self.tool.pr_numbers(NOTES + NOTES), [53, 41])

    def test_only_pull_requests_merged_into_the_branch_in_the_window(self):
        pulls = [
            pr(36, "Second", "feature/x", "2026-12-16T10:00:00Z"),
            pr(35, "First", "feature/x", "2026-12-16T09:00:00Z"),
            pr(20, "Older release", "feature/x", "2026-12-01T09:00:00Z"),
            pr(37, "Other branch", "feature/y", "2026-12-16T09:30:00Z"),
            pr(38, "Closed unmerged", "feature/x", None),
            pr(39, "After the parent", "feature/x", "2026-12-17T09:00:00Z"),
        ]
        got = self.tool.branch_prs(pulls, "feature/x", "2026-12-10T00:00:00Z", "2026-12-16T22:00:00Z")
        self.assertEqual([p["number"] for p in got], [35, 36])

    def test_section_goes_before_the_full_changelog(self):
        parent = {"number": 41, "title": "Big batch"}
        children = [{"number": 35, "title": "First"}, {"number": 36, "title": "Second"}]
        notes = self.tool.with_feature_prs(NOTES, self.tool.feature_section([(parent, children)]))
        self.assertIn("* Big batch (#41):\n  * First (#35)\n  * Second (#36)\n", notes)
        self.assertLess(notes.index("feature branches"), notes.index("**Full Changelog**"))

    def test_notes_stay_the_same_without_feature_branches(self):
        self.assertEqual(self.tool.with_feature_prs(NOTES, self.tool.feature_section([])), NOTES)


if __name__ == "__main__":
    unittest.main()
