"""Package and import lines pasted in the message (instead of attached as a
snippet) get the rule of code blocks: route segments become pkg aliases."""

from __future__ import annotations

import unittest

from codeveil.core.allowlist import Allowlist
from codeveil.core.mapping import Mapping
from codeveil.core.restore import restore_prose
from codeveil.core.textproc import Options, Report, transform_prose

TEXT = (
    "Look at this:\n"
    "package com.acmecorp.health.net\n"
    "import com.acmecorp.health.models.PatientResponse\n"
    "import com.acmecorp.health.util.*\n"
    "The import of things is fine; package management too.\n"
)
SECRETS = ("acmecorp", "health", "net", "models", "util")


class TestProseStatements(unittest.TestCase):

    def transform(self, text, allowlist=None):
        mapping = Mapping()
        report = Report()
        out = transform_prose(text, mapping, allowlist or Allowlist.load_default(),
                              Options(), report)
        return out, mapping, report

    def test_route_segments_become_pkg_aliases(self):
        out, mapping, report = self.transform(TEXT)
        lines = out.split("\n")
        self.assertEqual(lines[1], "package com.pkg1.pkg2.pkg3")
        self.assertRegex(lines[2], r"^import com\.pkg1\.pkg2\.pkg4\.Cls\d+$")
        self.assertEqual(lines[3], "import com.pkg1.pkg2.pkg5.*")
        self.assertEqual(lines[4], "The import of things is fine; package management too.")
        for secret in SECRETS:
            self.assertNotRegex("\n".join(lines[1:4]), r"\b%s\b" % secret)
        self.assertEqual(report.errors, [])

    def test_round_trip(self):
        out, mapping, _ = self.transform(TEXT)
        self.assertEqual(restore_prose(out, mapping).text, TEXT)

    def test_kept_route_stays(self):
        allowlist = Allowlist.load_default(active_units=frozenset(("kotlin",)))
        out, _, _ = self.transform("import androidx.lifecycle.ViewModel\n", allowlist)
        self.assertEqual(out, "import androidx.lifecycle.ViewModel\n")

    def test_quoted_lines_in_markdown(self):
        out, _, _ = self.transform("> import com.acmecorp.api.Client\n")
        self.assertRegex(out, r"^> import com\.pkg1\.pkg2\.Cls\d+\n$")


if __name__ == "__main__":
    unittest.main()
