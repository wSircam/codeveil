"""docs/libraries.md is generated from the library packs (tools/library_docs.py)."""

from __future__ import annotations

import importlib.util
import os
import unittest

from codeveil.languages import libraries
from codeveil.languages.libraries import parse_pack
from repo_paths import REPO_ROOT

ROOT = REPO_ROOT
TOOL = os.path.join(ROOT, "tools", "library_docs.py")


def load_tool():
    spec = importlib.util.spec_from_file_location("library_docs", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestLibraryDocs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = load_tool()

    def test_page_is_up_to_date(self):
        with open(os.path.join(ROOT, "docs", "libraries.md"), "r", encoding="utf-8") as handle:
            current = handle.read()
        self.assertEqual(
            current, self.tool.render(),
            "docs/libraries.md is stale: run python tools/library_docs.py")

    def test_every_builtin_pack_is_listed(self):
        page = self.tool.render()
        for pack in libraries.builtin_packs():
            with self.subTest(pack.id):
                self.assertIn("| %s |" % pack.name, page)

    def test_tested_versions_and_triggers(self):
        packs = (
            parse_pack("netkit", "@name NetKit\n@ecosystem jvm\n@packages com.example.net.\n"
                                 "@verified 1.2.0 1.4.1\nClient\n"),
            parse_pack("shapes", "@name Shapes\n@ecosystem swift\n@modules Shapes\nShapes\n"),
        )
        page = self.tool.render(packs)
        self.assertIn("`com.example.net.*`", page)
        self.assertIn("1.2.0, 1.4.1", page)
        self.assertIn("`import Shapes`", page)
        self.assertIn("| 1 | %s |" % self.tool.NOT_VERIFIED, page)


if __name__ == "__main__":
    unittest.main()
