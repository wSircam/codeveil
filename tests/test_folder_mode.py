"""Folder mode tests: send_turn, collect_changes, new_names_pending,
conflicts, atomicity, history and the complete walk-through.

Temporary directories are used for CODEVEIL_HOME and workspace_root and
the AI is simulated by editing files with Python.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

from codeveil.chats import ChatError, ChatStore
from codeveil.errors import ErrorCode
from codeveil.folder_mode import Fragment, collect_changes, new_names_pending, send_turn
from codeveil.template import load_folder_instructions
from codeveil.textproc import Options

GOLDEN_PROMPT = (
    "`searchBooks` in BookRepository calls `BookApi.search`. "
    "I want to add a language parameter that travels to the API."
)
GOLDEN_REPO = (
    "package com.shop.books\n"
    "\n"
    "import javax.inject.Inject\n"
    "\n"
    "class BookRepository @Inject constructor(private val api: BookApi) {\n"
    "    // gets books from the server\n"
    "    fun searchBooks(title: String): List<Book> {\n"
    '        println("hello searching $title")\n'
    "        return api.search(title)\n"
    "    }\n"
    "}"
)
GOLDEN_API = (
    "package com.shop.books\n\n"
    "import retrofit2.http.GET\n"
    "import retrofit2.http.Query\n\n"
    "interface BookApi {\n"
    '    @GET("books/search")\n'
    '    fun search(@Query("title") title: String): List<Book>\n'
    "}"
)
OBF_BLOCK_1 = (
    "package com.pkg1.pkg2\n\n"
    "import javax.inject.Inject\n\n"
    "class Cls1 @Inject constructor(private val prop1: Cls2) {\n"
    "    fun fn1(prop2: String): List<Cls3> {\n"
    '        println("STR_1")\n'
    "        return prop1.fn2(prop2)\n"
    "    }\n"
    "}"
)
OBF_BLOCK_2 = (
    "package com.pkg1.pkg2\n\n"
    "import retrofit2.http.GET\n"
    "import retrofit2.http.Query\n\n"
    "interface Cls2 {\n"
    '    @GET("STR_2")\n'
    '    fun fn2(@Query("STR_3") prop2: String): List<Cls3>\n'
    "}"
)
STARTER = (
    "Read INSTRUCTIONS.md and PROMPT.md in this folder, solve the task "
    "by editing the files and write RESPONSE.md."
)
EXTRA_CHECKER = (
    "class ExtraChecker {\n"
    "    fun runChecks(): Boolean {\n"
    "        return true\n"
    "    }\n"
    "}"
)


def read_file(path):
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def write_file(path, text):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


class FolderBase(unittest.TestCase):
    """Temporary directories and work chat."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = self._tmp.name
        self.home = os.path.join(self.base, "home")
        self.ai_root = os.path.join(self.base, "ai")
        self.workspace = os.path.join(self.ai_root, "codeveil")
        os.makedirs(self.home)
        os.makedirs(self.ai_root)
        self.store = ChatStore(self.home)
        self.chat = self.store.create(
            "test", "improve the project catalog", "folder", []
        )
        self.store.save(self.chat)

    def send(self, message, fragments, force=False, resolutions=None, config=None):
        return send_turn(
            self.chat,
            message,
            fragments,
            Options(),
            self.workspace,
            force=force,
            resolutions=resolutions,
            config=config,
            store=self.store,
        )

    def ws_path(self, *parts):
        return os.path.join(self.workspace, self.chat.id, *parts)

    def read(self, *parts):
        return read_file(self.ws_path(*parts))

    def chat_json(self):
        return read_file(os.path.join(self.home, "chats", self.chat.id + ".json"))


class TestFirstSend(FolderBase):
    """First send_turn with the golden example."""

    def test_first_send(self):
        result = self.send(
            GOLDEN_PROMPT,
            [
                Fragment("BookRepository.kt", GOLDEN_REPO),
                Fragment("BookApi.kt", GOLDEN_API),
            ],
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.starter_message, STARTER)
        ws = os.path.join(self.workspace, self.chat.id)
        for name in ("INSTRUCTIONS.md", "PROMPT.md", "Cls1.kt", "Cls2.kt"):
            self.assertTrue(os.path.isfile(os.path.join(ws, name)), name)
        self.assertEqual(read_file(os.path.join(ws, "Cls1.kt")), OBF_BLOCK_1)
        self.assertEqual(read_file(os.path.join(ws, "Cls2.kt")), OBF_BLOCK_2)
        self.assertTrue(os.path.isfile(os.path.join(ws, ".codeveil-chat")))
        self.assertEqual(
            read_file(os.path.join(ws, ".codeveil-chat")).strip(), self.chat.id
        )
        for name in os.listdir(ws):
            with open(os.path.join(ws, name), "rb") as handle:
                data = handle.read()
            self.assertNotIn(b"BookRepository", data)
            self.assertNotIn(b"searchBooks", data)
            self.assertNotIn(b"BookApi", data)
            self.assertNotIn(b"shop", data)
        self.assertFalse(any(name.endswith(".json") for name in os.listdir(ws)))
        saved_chat = self.store.load(self.chat.id)
        self.assertEqual(len(saved_chat.turns), 1)


class TestSecondTurn(FolderBase):
    """Only what is new is written; PROMPT.md lists the unchanged ones."""

    def prepare(self):
        result = self.send(
            GOLDEN_PROMPT,
            [
                Fragment("BookRepository.kt", GOLDEN_REPO),
                Fragment("BookApi.kt", GOLDEN_API),
            ],
        )
        self.assertTrue(result.ok)
        before = {}
        for name in ("Cls1.kt", "Cls2.kt"):
            path = os.path.join(self.workspace, self.chat.id, name)
            before[name] = (os.stat(path).st_mtime_ns, read_file(path))
        return before

    def test_the_other_files_are_not_rewritten(self):
        before = self.prepare()
        result = self.send("add validation", [Fragment("ExtraChecker.kt", EXTRA_CHECKER)])
        self.assertTrue(result.ok)
        for name in ("Cls1.kt", "Cls2.kt"):
            path = os.path.join(self.workspace, self.chat.id, name)
            state = (os.stat(path).st_mtime_ns, read_file(path))
            self.assertEqual(state, before[name])
        prompt = self.read("PROMPT.md")
        self.assertIn("Cls4.kt", prompt)
        self.assertIn("unchanged: Cls1.kt, Cls2.kt", prompt)


class TestResend(FolderBase):
    """Identical is unchanged; modified adds version 2."""

    def setUp(self):
        super().setUp()
        result = self.send(
            GOLDEN_PROMPT,
            [
                Fragment("BookRepository.kt", GOLDEN_REPO),
                Fragment("BookApi.kt", GOLDEN_API),
            ],
        )
        self.assertTrue(result.ok)

    def test_identical_is_unchanged(self):
        result = self.send("same", [Fragment("BookRepository.kt", GOLDEN_REPO)])
        self.assertTrue(result.ok)
        self.assertIn("Cls1.kt", result.unchanged)
        self.assertEqual(len(self.chat.blocks[0].versions), 1)
        self.assertIn("unchanged: Cls1.kt", self.read("PROMPT.md"))

    def test_modified_adds_version_2(self):
        modified = GOLDEN_REPO.replace(
            "api.search(title)", "api.search(title, title)"
        )
        result = self.send("tweak", [Fragment("BookRepository.kt", modified)])
        self.assertTrue(result.ok)
        record = self.chat.blocks[0]
        self.assertEqual(len(record.versions), 2)
        self.assertEqual(record.versions[-1].origin, "human")
        self.assertEqual(
            read_file(os.path.join(self.workspace, self.chat.id, "Cls1.kt")),
            record.versions[-1].obf_text,
        )
        self.assertIn("updated by the human", self.read("PROMPT.md"))
        self.assertIn("Cls1.kt", self.read("PROMPT.md"))


class TestConflict(FolderBase):
    """Conflict between the AI edit and the human one."""

    def setUp(self):
        super().setUp()
        result = self.send("base", [Fragment("BookRepository.kt", GOLDEN_REPO)])
        self.assertTrue(result.ok)
        self.record = self.chat.blocks[0]

    def edit_as_ai(self):
        path = os.path.join(self.workspace, self.chat.id, "Cls1.kt")
        write_file(path, read_file(path) + "\nval prop9 = 1\n")

    def modified(self):
        return GOLDEN_REPO.replace("api.search(title)", "api.search(title, title)")

    def test_conflict_without_resolution(self):
        self.edit_as_ai()
        ai_state = read_file(os.path.join(self.workspace, self.chat.id, "Cls1.kt"))
        result = self.send("my change", [Fragment("BookRepository.kt", self.modified())])
        self.assertFalse(result.ok)
        self.assertEqual(result.error["code"], ErrorCode.EDIT_CONFLICT)
        self.assertEqual(result.conflicts[0]["block_id"], "b1")
        self.assertEqual(result.conflicts[0]["filename_real"], "BookRepository.kt")
        self.assertEqual(
            read_file(os.path.join(self.workspace, self.chat.id, "Cls1.kt")),
            ai_state,
        )
        self.assertEqual(len(self.record.versions), 1)
        self.assertEqual(len(self.store.load(self.chat.id).turns), 1)

    def test_human_resolution(self):
        self.edit_as_ai()
        result = self.send(
            "my change",
            [Fragment("BookRepository.kt", self.modified())],
            resolutions={"b1": "human"},
        )
        self.assertTrue(result.ok)
        record = self.chat.blocks[0]
        self.assertEqual(
            read_file(os.path.join(self.workspace, self.chat.id, "Cls1.kt")),
            record.versions[-1].obf_text,
        )

    def test_ai_resolution(self):
        self.edit_as_ai()
        ai_state = read_file(os.path.join(self.workspace, self.chat.id, "Cls1.kt"))
        result = self.send(
            "my change",
            [Fragment("BookRepository.kt", self.modified())],
            resolutions={"b1": "ai"},
        )
        self.assertTrue(result.ok)
        self.assertEqual(
            read_file(os.path.join(self.workspace, self.chat.id, "Cls1.kt")),
            ai_state,
        )
        self.assertEqual(self.chat.blocks[0].versions[-1].origin, "ai")


class TestBlocks(FolderBase):
    """Labels, suffixes and new/update/auto modes."""

    def test_same_file_two_labels(self):
        result = self.send(
            "two parts",
            [
                Fragment("Extra.kt", "class Extra {\n    val datum = 1\n}", label="part1"),
                Fragment("Extra.kt", "class Extra {\n    val datum2 = 2\n}", label="part2"),
            ],
        )
        self.assertTrue(result.ok)
        ws = os.path.join(self.workspace, self.chat.id)
        self.assertTrue(os.path.isfile(os.path.join(ws, "Cls1.kt")))
        self.assertTrue(os.path.isfile(os.path.join(ws, "Cls1__2.kt")))

    def test_mode_new_with_existing_key(self):
        self.send("first", [Fragment("Extra.kt", "class Extra {}")])
        with self.assertRaises(ChatError) as caught:
            self.send("other", [Fragment("Extra.kt", "class Extra {}", mode="new")])
        self.assertEqual(caught.exception.code, ErrorCode.LABEL_EXISTS)

    def test_mode_update_without_key(self):
        with self.assertRaises(ChatError) as caught:
            self.send("first", [Fragment("Extra.kt", "class Extra {}", mode="update")])
        self.assertEqual(caught.exception.code, ErrorCode.BLOCK_TO_UPDATE_MISSING)

    def test_mode_auto_updates(self):
        self.send("first", [Fragment("Extra.kt", "class Extra {\n    val datum = 1\n}")])
        self.send("second", [Fragment("Extra.kt", "class Extra {\n    val datum = 2\n}")])
        self.assertEqual(len(self.chat.blocks[0].versions), 2)

    def test_invalid_names_have_codes(self):
        cases = (
            ("", ErrorCode.NAME_EMPTY),
            ("a/b.kt", ErrorCode.NAME_HAS_SEPARATORS),
            ("PROMPT.md", ErrorCode.NAME_RESERVED),
        )
        for name, code in cases:
            with self.assertRaises(ChatError) as caught:
                self.send("hello", [Fragment(name, "class A")])
            self.assertEqual(caught.exception.code, code, name)
        with self.assertRaises(ChatError) as caught:
            self.send("hello", [Fragment("data.xyz", "x")])
        self.assertEqual(caught.exception.code, ErrorCode.UNSUPPORTED_EXTENSION)
        with self.assertRaises(ChatError) as caught:
            self.send("", [])
        self.assertEqual(caught.exception.code, ErrorCode.EMPTY_SEND)


class TestAtomicity(FolderBase):
    """With errors nothing is written or saved."""

    def prepare(self):
        result = self.send("base", [Fragment("BookRepository.kt", GOLDEN_REPO)])
        self.assertTrue(result.ok)
        return (self.chat_json(), self.read("Cls1.kt"))

    def test_leak_without_force(self):
        before = self.prepare()
        result = self.send(
            "look at https://example.com/x",
            [Fragment("BookRepository.kt", GOLDEN_REPO + "\n// change")],
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.error["code"], ErrorCode.LEAKS_DETECTED)
        self.assertTrue(result.report.errors)
        self.assertEqual(self.chat_json(), before[0])
        self.assertEqual(self.read("Cls1.kt"), before[1])

    def test_leak_with_force_does_not_block(self):
        result = self.send(
            "look at https://example.com/x",
            [Fragment("BookRepository.kt", GOLDEN_REPO)],
            force=True,
        )
        self.assertTrue(result.ok)
        self.assertTrue(result.report.errors)

    def test_failed_round_trip_writes_nothing(self):
        before = self.prepare()
        modified = GOLDEN_REPO.replace(
            "api.search(title)", "api.search(title, title)"
        )
        with mock.patch(
            "codeveil.folder_mode.check_roundtrip",
            return_value=(
                "round-trip error: first different token at"
                " position 1 (type IDENT)"
            ),
        ):
            with self.assertRaises(ChatError) as caught:
                self.send(
                    "change", [Fragment("BookRepository.kt", modified)], force=True
                )
        self.assertEqual(caught.exception.code, ErrorCode.ROUNDTRIP_FAILED)
        self.assertEqual(self.chat_json(), before[0])
        self.assertEqual(self.read("Cls1.kt"), before[1])


class TestNew(FolderBase):
    """NEW_ in a fragment is left as it is and is not a leak."""

    def test_new_in_fragment(self):
        code = "class NEW_Validator {\n    val NEW_limit = 10\n}"
        result = self.send("add validator", [Fragment("Extra.kt", code)])
        self.assertTrue(result.ok)
        self.assertEqual(result.report.errors, [])
        content = self.read("File1.kt")
        self.assertIn("NEW_Validator", content)
        self.assertIn("NEW_limit", content)


class TestHistory(FolderBase):
    """History re-obfuscated with the current map and trimming."""

    def test_word_recognized_later(self):
        self.send("review the runChecks() function of the catalog", [])
        self.send("add validation", [Fragment("ExtraChecker.kt", EXTRA_CHECKER)])
        self.send("continue", [])
        prompt = self.read("PROMPT.md")
        self.assertIn("### Turn 1", prompt)
        self.assertNotIn("runChecks", prompt)
        self.assertRegex(prompt, r"### Turn 1\n[^\n]*(?:fn|prop)[0-9]+\(")

    def test_trimmed_history(self):
        self.send("a" * 30000, [])
        self.send("continue", [])
        prompt = self.read("PROMPT.md")
        self.assertIn("(history trimmed)", prompt)

    def test_obfuscated_goal(self):
        self.chat.goal = "improve the BookCatalog of the shop"
        result = self.send("we start", [Fragment("Extra.kt", "class Extra {\n    val datum = 1\n}")])
        self.assertTrue(result.ok)
        prompt = self.read("PROMPT.md")
        self.assertNotIn("BookCatalog", prompt)
        self.assertIn("## Chat goal", prompt)


class TestCollect(FolderBase):
    """collect_changes with simulated AI edits."""

    def setUp(self):
        super().setUp()
        result = self.send(
            GOLDEN_PROMPT,
            [
                Fragment("BookRepository.kt", GOLDEN_REPO),
                Fragment("BookApi.kt", GOLDEN_API),
            ],
        )
        self.assertTrue(result.ok)
        ws = os.path.join(self.workspace, self.chat.id)
        write_file(
            os.path.join(ws, "Cls1.kt"),
            OBF_BLOCK_1 + "\nval prop9 = Cls99.count\n",
        )
        write_file(
            os.path.join(ws, "NEW_Validator.kt"),
            "class NEW_Validator {\n    val NEW_field = 1\n}",
        )
        write_file(os.path.join(ws, "x.txt"), "notes")
        write_file(
            os.path.join(ws, "RESPONSE.md"),
            "## Notes\nAdjustment in Cls1 done.\n\n## Requests\n- I need to see the full Cls3.\n",
        )
        os.remove(os.path.join(ws, "Cls2.kt"))

    def statuses(self, result):
        return {change.name_alias: change.status for change in result.files}

    def test_changes(self):
        result = collect_changes(self.chat, store=self.store)
        statuses = self.statuses(result)
        self.assertEqual(statuses["Cls1.kt"], "modified")
        self.assertEqual(statuses["NEW_Validator.kt"], "new")
        self.assertEqual(statuses["x.txt"], "unexpected")
        self.assertEqual(statuses["Cls2.kt"], "deleted")
        modified = [f for f in result.files if f.status == "modified"][0]
        self.assertIn("BookRepository.kt (before)", modified.diff)
        self.assertIn("(after)", modified.diff)
        new = [f for f in result.files if f.status == "new"][0]
        self.assertEqual(
            new.after_real, "class NEW_Validator {\n    val NEW_field = 1\n}"
        )
        self.assertIn("Cls99", result.unknown_aliases)
        self.assertEqual(result.notes, "Adjustment in BookRepository done.")
        self.assertEqual(result.requests, ["- I need to see the full Book."])
        self.assertEqual(result.new_names["NEW_Validator"], 1)
        self.assertEqual(result.new_names["NEW_field"], 1)
        chat = self.store.load(self.chat.id)
        record = [b for b in chat.blocks if b.block_id == "b1"][0]
        self.assertEqual(record.versions[-1].origin, "ai")
        self.assertEqual(chat.pending_requests, ["- I need to see the full Cls3."])
        self.assertEqual(chat.turns[-1].role, "response")

    def test_idempotence_and_pending(self):
        collect_changes(self.chat, store=self.store)
        versions_before = sum(len(b.versions) for b in self.chat.blocks)
        turns_before = len(self.chat.turns)
        result = collect_changes(self.chat, store=self.store)
        self.assertTrue(all(f.status == "unchanged" for f in result.files))
        self.assertEqual(
            sum(len(b.versions) for b in self.chat.blocks), versions_before
        )
        self.assertEqual(len(self.chat.turns), turns_before)
        pending = new_names_pending(self.chat)
        self.assertEqual(pending["NEW_Validator"], ["NEW_Validator.kt"])
        self.assertIn("NEW_field", pending)
        self.chat.resolved_new.append("NEW_field")
        self.assertNotIn("NEW_field", new_names_pending(self.chat))

    def test_spanish_headings_are_not_parsed(self):
        ws = os.path.join(self.workspace, self.chat.id)
        write_file(os.path.join(ws, "RESPONSE.md"), "## Notas\nhola\n\n## Pedidos\n- algo\n")
        result = collect_changes(self.chat, store=self.store)
        self.assertEqual(result.notes, "")
        self.assertEqual(result.requests, [])


class TestControl(FolderBase):
    """Control files and cli_instructions_filename."""

    def prepare(self):
        result = self.send("base", [Fragment("Extra.kt", "class Extra {\n    val datum = 1\n}")])
        self.assertTrue(result.ok)

    def test_control_modified_by_the_ai(self):
        self.prepare()
        ws = os.path.join(self.workspace, self.chat.id)
        write_file(os.path.join(ws, "INSTRUCTIONS.md"), "AI text\n")
        result = collect_changes(self.chat, store=self.store)
        self.assertTrue(any("control" in w for w in result.warnings))
        self.send("resend", [])
        self.assertEqual(self.read("INSTRUCTIONS.md"), load_folder_instructions())

    def test_cli_filename(self):
        result = self.send(
            "message",
            [Fragment("Extra.kt", "class Extra {\n    val datum = 1\n}")],
            config={"cli_instructions_filename": "AGENTS.md"},
        )
        self.assertTrue(result.ok)
        ws = os.path.join(self.workspace, self.chat.id)
        self.assertEqual(
            read_file(os.path.join(ws, "AGENTS.md")),
            read_file(os.path.join(ws, "INSTRUCTIONS.md")),
        )
        write_file(os.path.join(ws, "RESPONSE.md"), "## Notes\ndone\n")
        collect = collect_changes(
            self.chat, config={"cli_instructions_filename": "AGENTS.md"}, store=self.store
        )
        self.assertFalse(any(f.name_alias == "AGENTS.md" for f in collect.files))

    def test_invalid_cli_filename(self):
        for name in ("sub/dir.md", ".."):
            with self.assertRaises(ChatError) as caught:
                self.send("message", [], config={"cli_instructions_filename": name})
            self.assertEqual(caught.exception.code, ErrorCode.INVALID_CLI_FILENAME)


class TestCompleteWalkthrough(FolderBase):
    """Complete walk-through without real names or leftovers."""

    def test_walkthrough(self):
        result = self.send(
            GOLDEN_PROMPT,
            [
                Fragment("BookRepository.kt", GOLDEN_REPO),
                Fragment("BookApi.kt", GOLDEN_API),
            ],
        )
        self.assertTrue(result.ok)
        ws = os.path.join(self.ai_root, "codeveil", self.chat.id)
        write_file(
            os.path.join(ws, "RESPONSE.md"),
            "## Notes\nChange done in Cls1.\n\n## Requests\n- Nothing for now.\n",
        )
        write_file(os.path.join(ws, "Cls1.kt"), OBF_BLOCK_1 + "\nval NEW_extra = 1\n")
        collect = collect_changes(self.chat, store=self.store)
        self.assertTrue(collect.files)
        self.store.delete(self.chat.id)
        self.assertFalse(os.path.exists(ws))
        for root, dirs, files in os.walk(self.ai_root):
            for name in files:
                with open(os.path.join(root, name), "rb") as handle:
                    data = handle.read()
                self.assertNotIn(b"BookRepository", data)
                self.assertNotIn(b"searchBooks", data)
                self.assertNotIn(b"BookApi", data)


class TestScanPlainWords(unittest.TestCase):
    """plain_words_matching only excuses lowercase words."""

    def _scan(self, text, plain):
        from types import SimpleNamespace

        from codeveil.folder_mode import _scan_written_text
        from codeveil.mapping import Mapping
        from codeveil.textproc import Report

        mapping = Mapping()
        mapping.ensure_symbol("Payments", "Cls")
        mapping.ensure_symbol("amount", "prop")
        work = SimpleNamespace(
            terms=[], goal="review Payments and the amount", turns=[], mapping=mapping
        )
        report = Report()
        prose_report = Report()
        prose_report.plain_words_matching.extend(plain)
        _scan_written_text(text, work, "", report, prose_report)
        return report

    def test_excused_lowercase(self):
        report = self._scan("review Cls1 and the amount", ["amount"])
        self.assertEqual(report.errors, [])

    def test_uppercase_not_excused(self):
        report = self._scan("review Payments and the amount", ["Payments", "amount"])
        self.assertEqual(len(report.errors), 1)
        self.assertNotIn("Payments", report.errors[0])


if __name__ == "__main__":
    unittest.main()
