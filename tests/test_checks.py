"""Tests for checks.py and the check-allowlist subcommand."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from codeveil import __main__ as cli
from codeveil.core.checks import check_allowlist


def _repo_data_dir() -> str:
    return os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "codeveil",
        "data",
    )


def _write_file(directory, sub, name, content):
    sub_dir = os.path.join(directory, sub)
    os.makedirs(sub_dir, exist_ok=True)
    with open(os.path.join(sub_dir, name), "w", encoding="utf-8") as handle:
        handle.write(content)


def _run_cli(argv):
    """Run the CLI capturing stdout. Returns (code, output)."""
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        code = cli.main(argv)
    return code, buffer.getvalue()


class TestCheckAllowlistDetections(unittest.TestCase):
    """Detections over temporary directories with fake data."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data_dir = self.temp.name

    def tearDown(self):
        self.temp.cleanup()

    def test_non_ascii(self):
        # chr(237) is an accented "i"; the character itself is not written in the file.
        _write_file(self.data_dir, "base", "books.txt", "Novel" + chr(237) + "a\n")
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 1)
        self.assertIn("base/books.txt:1", problems[0])
        self.assertIn("non-ASCII character", problems[0])

    def test_line_with_spaces(self):
        _write_file(self.data_dir, "base", "books.txt", "two words\n")
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 1)
        self.assertIn("base/books.txt:1", problems[0])
        self.assertIn("line with spaces", problems[0])

    def test_invalid_identifier(self):
        _write_file(self.data_dir, "base", "books.txt", "1book\n")
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 1)
        self.assertIn("base/books.txt:1", problems[0])
        self.assertIn("invalid identifier", problems[0])

    def test_case_insensitive_duplicate(self):
        _write_file(self.data_dir, "base", "books.txt", "Book\nbook\n")
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 1)
        self.assertIn("base/books.txt:2", problems[0])
        self.assertIn("duplicate", problems[0])

    def test_duplicate_in_different_blocks(self):
        _write_file(self.data_dir, "base", "books.txt", "# a\nBook\n\n# b\nBook\n")
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 1)
        self.assertIn("duplicate", problems[0])

    def test_unsorted_block(self):
        _write_file(self.data_dir, "base", "books.txt", "Loan\nAuthor\n")
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 1)
        self.assertIn("base/books.txt:2", problems[0])
        self.assertIn("unsorted block", problems[0])

    def test_blocks_separated_by_comments_and_blank_lines(self):
        _write_file(
            self.data_dir,
            "base",
            "books.txt",
            "# section 1\nZebra\n\n# section 2\nAbacus\n",
        )
        problems = check_allowlist(self.data_dir)
        self.assertEqual(problems, [])

    def test_order_within_block_is_ok(self):
        # The order is case-insensitive: "abacus2" comes after "Abacus".
        _write_file(self.data_dir, "base", "books.txt", "Abacus\nabacus2\nZebra\n")
        problems = check_allowlist(self.data_dir)
        self.assertEqual(problems, [])

    def test_does_not_quote_content(self):
        # "1SecretName" is invalid (starts with a digit) and yields a problem;
        # the message never quotes the content of the line.
        _write_file(self.data_dir, "base", "books.txt", "1SecretName\n")
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 1)
        self.assertNotIn("SecretName", problems[0])

    def test_sorted_by_path_and_line(self):
        _write_file(self.data_dir, "base", "aaa.txt", "1x\n")
        _write_file(self.data_dir, "base", "zzz.txt", "1y\n")
        _write_file(self.data_dir, "teams", "mmm.txt", "1z\n")
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 3)
        self.assertEqual(problems[0].split(":")[0], "base/aaa.txt")
        self.assertEqual(problems[1].split(":")[0], "base/zzz.txt")
        self.assertEqual(problems[2].split(":")[0], "teams/mmm.txt")

    def test_unreadable_file_does_not_raise(self):
        # A directory where a file is expected makes the read fail.
        os.makedirs(os.path.join(self.data_dir, "base", "roto.txt"))
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 1)
        self.assertIn("could not read", problems[0])

    def test_missing_data_dir_does_not_raise(self):
        problems = check_allowlist(os.path.join(self.data_dir, "does-not-exist"))
        self.assertEqual(problems, [])


class TestPackagePrefixes(unittest.TestCase):
    """Special case package_prefixes.txt: own pattern, no ordering."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data_dir = self.temp.name

    def test_valid_prefixes(self):
        _write_file(
            self.data_dir,
            "base",
            "package_prefixes.txt",
            "# prefixes\nandroid.\ncom.google.\norg.junit.\n",
        )
        self.assertEqual(check_allowlist(self.data_dir), [])

    def test_invalid_prefix(self):
        _write_file(
            self.data_dir,
            "base",
            "package_prefixes.txt",
            "android\nCom.Google.\ncom..google.\n",
        )
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 3)
        for problem in problems:
            self.assertIn("invalid package prefix", problem)

    def test_unordered_prefixes_are_not_reported(self):
        _write_file(
            self.data_dir,
            "base",
            "package_prefixes.txt",
            "zoo.\nandroid.\n",
        )
        self.assertEqual(check_allowlist(self.data_dir), [])


class TestRealRepoLists(unittest.TestCase):
    """check_allowlist over the real repo lists returns empty."""

    def test_real_lists_have_no_problems(self):
        self.assertEqual(check_allowlist(_repo_data_dir()), [])


class TestCliCheckAllowlist(unittest.TestCase):
    """check-allowlist subcommand and CLI compatibility."""

    def test_cli_ok_over_real_lists(self):
        code, output = _run_cli(["check-allowlist"])
        self.assertEqual(code, 0)
        self.assertIn("check-allowlist: OK", output)

    def test_cli_without_arguments_starts_server(self):
        # Without a subcommand the CLI starts the local server. The
        # delegation is verified without actually starting the server.
        with mock.patch("codeveil.web.server.launch_server", return_value=0) as patched:
            code, _ = _run_cli([])
        self.assertEqual(code, 0)
        patched.assert_called_once_with(port=None, open_browser=True)

    def test_cli_no_open_disables_browser(self):
        with mock.patch("codeveil.web.server.launch_server", return_value=0) as patched:
            _run_cli(["--no-open", "--port", "8783"])
        patched.assert_called_once_with(port=8783, open_browser=False)

    def test_cli_open_alias_is_a_noop(self):
        with mock.patch("codeveil.web.server.launch_server", return_value=0) as patched:
            _run_cli(["--open"])
        patched.assert_called_once_with(port=None, open_browser=True)

    def test_open_flag_hidden_from_help(self):
        self.assertNotIn("--open ", cli.build_parser().format_help())
        self.assertIn("--no-open", cli.build_parser().format_help())

    def test_cli_version(self):
        buffer = io.StringIO()
        with self.assertRaises(SystemExit) as context:
            with redirect_stdout(buffer):
                cli.main(["--version"])
        self.assertEqual(context.exception.code, 0)
        self.assertIn("codeveil", buffer.getvalue())

    def test_cli_problems_exit_1(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        # Patch the data/ resolution to point to a temporary dir.
        original = cli.check_allowlist
        cli.check_allowlist = lambda data_dir=None: ["base/x.txt:2: invalid identifier"]
        try:
            code, output = _run_cli(["check-allowlist"])
        finally:
            cli.check_allowlist = original
        self.assertEqual(code, 1)
        self.assertIn("base/x.txt:2: invalid identifier", output)
        self.assertNotIn("OK", output)


if __name__ == "__main__":
    unittest.main()
