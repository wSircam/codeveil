"""Files with the same name from different folders.

The dialog gives each one a local folder label (the shortest folder suffix
that tells them apart); the AI only gets the obfuscated file name plus a
neutral " #n" marker; the answer is restored to the local display names;
and a later send lands on the same blocks.
"""

from __future__ import annotations

import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import BaseApi, FakeProvider  # noqa: E402

from codeveil.chat import template  # noqa: E402
from codeveil.chat.chats import ChatError, display_name  # noqa: E402
from codeveil.chat.response import restore_response  # noqa: E402
from codeveil.chat.turns import Fragment, _validate_label  # noqa: E402
from codeveil.chat.views import chat_view  # noqa: E402
from codeveil.ui_logic import attachments as att  # noqa: E402
from codeveil.ui_logic.messages import msg  # noqa: E402

EXTS = [".kt", ".kts", ".xml"]
ROOT = os.path.abspath(os.path.join(os.sep, "work", "acme", "achievements"))
NAME = "ItemDiffCallback.kt"


def src(*folders, name=NAME) -> str:
    return att.source_path(os.path.join(ROOT, *folders, name))


def row(*folders, name=NAME, checked=True, text="class X\n"):
    return att.Row(name, text=text, lines=1, bytes=len(text), checked=checked,
                   source=src(*folders, name=name))


class LabelTests(unittest.TestCase):
    """assign_labels / evaluate_selection / add_selected."""

    def test_pair_gets_the_shortest_distinct_folder_suffix(self):
        groups, stages, other = row("groups", "adapter"), row("stages", "adapter"), \
            row("groups", name="Other.kt")
        evaluation = att.evaluate_selection([groups, stages, other], [], EXTS)
        self.assertTrue(evaluation.can_add, evaluation.row_errors)
        self.assertEqual((groups.label, stages.label, other.label),
                         ("groups/adapter", "stages/adapter", ""))
        self.assertEqual(att.row_notices(stages),
                         [msg("attach.shownAs", name="stages/adapter/" + NAME)])
        self.assertEqual(att.row_notices(other), [])

    def test_one_folder_is_enough_when_it_differs(self):
        first, second = row("a"), row("b")
        att.assign_labels([first, second])
        self.assertEqual((first.label, second.label), ("a", "b"))

    def test_three_level_collision(self):
        rows = [row("a", "x", "y"), row("b", "x", "y"), row("a", "z", "y")]
        self.assertTrue(att.evaluate_selection(rows, [], EXTS).can_add)
        self.assertEqual([r.label for r in rows], ["a/x/y", "b/x/y", "z/y"])

    def test_unchecking_one_gives_back_the_plain_name(self):
        groups, stages = row("groups", "adapter"), row("stages", "adapter", checked=False)
        att.evaluate_selection([groups, stages], [], EXTS)
        self.assertEqual((groups.label, stages.label), ("", ""))

    def test_a_rename_wins(self):
        groups, stages = row("groups", "adapter"), row("stages", "adapter")
        stages.name = "StageDiff.kt"
        att.evaluate_selection([groups, stages], [], EXTS)
        self.assertEqual((groups.label, stages.label), ("", ""))

    def test_added_fragments_carry_label_and_source_and_the_payload_too(self):
        groups, stages = row("groups", "adapter"), row("stages", "adapter")
        added = att.add_selected([groups, stages], [], EXTS)
        self.assertEqual([(f["filename"], f["label"], f["source"]) for f in added],
                         [(NAME, "groups/adapter", groups.source),
                          (NAME, "stages/adapter", stages.source)])
        payload = att.fragments_payload(added)
        self.assertEqual([p["label"] for p in payload], ["groups/adapter", "stages/adapter"])
        self.assertNotIn("full", payload[0])
        pill = att.pill_label(added[1], att.language_entries())
        self.assertEqual(pill.params["name"], "stages/adapter/" + NAME)

    def test_same_file_twice_is_still_a_duplicate(self):
        pending = att.add_selected([row("groups", "adapter")], [], EXTS)
        again = row("groups", "adapter")
        evaluation = att.evaluate_selection([again], pending, EXTS)
        self.assertEqual(evaluation.row_errors, {0: msg("attach.snippetExists")})
        self.assertFalse(evaluation.can_add)

    def test_another_file_with_a_pending_name_gets_its_own_label(self):
        pending = att.add_selected([row("groups", "adapter")], [], EXTS)
        self.assertEqual(pending[0]["label"], "")  # alone: plain name
        stages = row("stages", "adapter")
        self.assertTrue(att.evaluate_selection([stages], pending, EXTS).can_add)
        self.assertEqual(stages.label, "stages/adapter")

    def test_a_typed_snippet_with_that_name_is_still_a_duplicate(self):
        typed = [{"filename": NAME, "label": "", "code": "x", "mode": "auto"}]
        evaluation = att.evaluate_selection([row("groups", "adapter")], typed, EXTS)
        self.assertEqual(evaluation.row_errors, {0: msg("attach.snippetExists")})

    def test_identical_identities_are_a_repeated_name(self):
        first = att.Row(NAME, lines=1, bytes=1, checked=True)  # no known file
        second = att.Row(NAME, lines=1, bytes=1, checked=True)
        evaluation = att.evaluate_selection([first, second], [], EXTS)
        self.assertEqual(evaluation.row_errors[1], msg("attach.repeatedName"))

    def test_attaching_again_reuses_the_block_labels(self):
        blocks = [
            {"filename_real": NAME, "label": "groups/adapter", "source": src("groups", "adapter")},
            {"filename_real": NAME, "label": "stages/adapter", "source": src("stages", "adapter")},
        ]
        # One of them alone still lands on its block.
        stages = row("stages", "adapter")
        att.assign_labels([stages], [], blocks)
        self.assertEqual(stages.label, "stages/adapter")
        # A third file is told apart from both blocks.
        third = row("other", "adapter")
        att.assign_labels([third], [], blocks)
        self.assertEqual(third.label, "other/adapter")

    def test_a_plain_block_keeps_its_name_and_a_new_file_is_told_apart(self):
        blocks = [{"filename_real": NAME, "label": "", "source": src("groups", "adapter")}]
        groups, stages = row("groups", "adapter"), row("stages", "adapter")
        att.assign_labels([groups, stages], [], blocks)
        self.assertEqual((groups.label, stages.label), ("", "stages/adapter"))
        stages_alone = row("stages", "adapter")
        att.assign_labels([stages_alone], [], blocks)
        self.assertEqual(stages_alone.label, "stages/adapter")

    def test_a_block_without_source_is_adopted_by_a_lone_file(self):
        blocks = [{"filename_real": NAME, "label": ""}]  # typed snippet or older chat
        alone = row("groups", "adapter")
        att.assign_labels([alone], [], blocks)
        self.assertEqual(alone.label, "")

    def test_deleted_blocks_do_not_count(self):
        blocks = [{"filename_real": NAME, "label": "", "source": src("x"), "deleted": True}]
        alone = row("groups", "adapter")
        att.assign_labels([alone], [], blocks)
        self.assertEqual(alone.label, "")

    def test_display_names_agree(self):
        self.assertEqual(att.display_name(NAME, "a/b"), display_name(NAME, "a/b"))
        self.assertEqual(att.display_name(NAME, ""), display_name(NAME))

    def test_editing_one_of_two_same_name_snippets_is_no_duplicate(self):
        added = att.add_selected([row("groups", "adapter"), row("stages", "adapter")], [], EXTS)
        entries = att.language_entries()
        kotlin = att.language_of_name(NAME, entries)
        error = att.save_fragment(added, NAME, "", kotlin, entries, editing=added[1])
        self.assertIsNone(error)


class LabelValidationTests(unittest.TestCase):
    def test_folder_labels(self):
        self.assertEqual(_validate_label(" groups/adapter "), "groups/adapter")
        self.assertEqual(_validate_label(""), "")
        for bad in ("a//b", "../a", "a/./b", "a\\b", "/a", "a/"):
            with self.assertRaises(ChatError, msg=bad):
                _validate_label(bad)


GROUPS_CODE = (
    "package com.acme.achievements.groups.adapter\n\n"
    "class ItemDiffCallback {\n"
    "    fun sameGroup(first: Int, second: Int): Boolean = first == second\n"
    "}"
)
STAGES_CODE = (
    "package com.acme.achievements.stages.adapter\n\n"
    "class ItemDiffCallback {\n"
    "    fun sameStage(first: Int, second: Int): Boolean = first >= second\n"
    "}"
)
SECRETS = ("groups/adapter", "stages/adapter", "acme", "achievements", "work/", ROOT)
FILE_LINE = re.compile(r"^File: (.+)$", re.MULTILINE)


class EchoProvider(FakeProvider):
    """Answers about the second block, quoting its alias as it was sent."""

    def response(self):
        content = self.received[-1]["body"]["messages"][-1]["content"]
        aliases = FILE_LINE.findall(content)
        second = [a for a in aliases if a.endswith(" #2")]
        alias = second[0] if second else aliases[-1]
        base = alias.split(" #")[0]
        text = ("In `%s` the check differs from %s.\n\nFile: %s\n```kotlin\nclass %s\n```"
                % (alias, base, alias, base.split(".")[0]))
        return 200, {"choices": [{"message": {"role": "assistant", "content": text}}]}


class SameNameApi(BaseApi):
    """API chat helpers: the echo provider and the two same-name fragments."""

    def echo(self):
        fake = EchoProvider()
        self.addCleanup(fake.close)
        from keyring_stub import put_key
        from test_api import KEY, config_for
        put_key(self.home, "fake", KEY, config_for(fake)["providers"][0])
        return fake

    def fragments(self, groups=GROUPS_CODE, stages=STAGES_CODE):
        return [
            Fragment(NAME, groups, label="groups/adapter", source=src("groups", "adapter")),
            Fragment(NAME, stages, label="stages/adapter", source=src("stages", "adapter")),
        ]


class SendTests(SameNameApi):
    """What reaches the AI, the restored answer and stable blocks."""

    def test_unique_neutral_names_and_restored_answer(self):
        fake = self.echo()
        result = self.send(fake, "compare both callbacks", self.fragments())
        self.assertTrue(result.ok, result.error)
        raw = fake.received[0]["raw"]
        for secret in SECRETS + (NAME, "ItemDiffCallback"):
            self.assertNotIn(secret, raw)
        content = fake.received[0]["body"]["messages"][-1]["content"]
        aliases = FILE_LINE.findall(content)
        self.assertEqual(len(aliases), 2)
        self.assertEqual(aliases[1], aliases[0] + " #2")
        self.assertIn("```kotlin", content.split(aliases[1], 1)[1])
        blocks = [b for b in self.chat.blocks]
        self.assertEqual([(b.label, b.source) for b in blocks],
                         [("groups/adapter", src("groups", "adapter")),
                          ("stages/adapter", src("stages", "adapter"))])
        # The answer shows the local display names (code block and prose).
        response = result.response
        code = [s for s in response["segments"] if s["type"] == "code"][0]
        self.assertEqual(code["name"], "stages/adapter/" + NAME)
        self.assertEqual(code["language"], "kotlin")
        text = response["segments"][0]["text"]
        self.assertIn("`stages/adapter/%s`" % NAME, text)
        self.assertIn("from groups/adapter/%s." % NAME, text)
        self.assertFalse([w for w in response["warnings"] if "marker" in w], response["warnings"])
        # The stored chat view shows the same.
        view = chat_view(self.chat)
        segments = view["turns"][-1]["segments"]
        self.assertEqual([s["name"] for s in segments if s["type"] == "code"],
                         ["stages/adapter/" + NAME])
        self.assertEqual([b["label"] for b in view["blocks"]], ["groups/adapter", "stages/adapter"])

    def test_a_second_send_reuses_the_same_blocks(self):
        fake = self.echo()
        self.assertTrue(self.send(fake, "first", self.fragments()).ok)
        aliases = [b.file_alias for b in self.chat.blocks]
        changed = STAGES_CODE.replace(">=", ">")
        only_stages = [self.fragments(stages=changed)[1]]
        result = self.send(fake, "second", only_stages)
        self.assertTrue(result.ok, result.error)
        self.assertEqual(len(self.chat.blocks), 2)
        self.assertEqual([b.file_alias for b in self.chat.blocks], aliases)
        self.assertEqual([len(b.versions) for b in self.chat.blocks], [1, 2])
        content = fake.received[1]["body"]["messages"][-1]["content"]
        self.assertEqual(FILE_LINE.findall(content), [aliases[1]])
        for secret in SECRETS:
            self.assertNotIn(secret, fake.received[1]["raw"])

    def test_chat_file_keeps_label_and_source_locally(self):
        fake = self.echo()
        self.assertTrue(self.send(fake, "first", self.fragments()).ok)
        stored = self.chat_json()
        self.assertIn('"label": "stages/adapter"', stored)
        self.assertIn('"source": "%s"' % src("stages", "adapter"), stored)
        reloaded = self.store.load(self.chat.id)
        self.assertEqual([b.source for b in reloaded.blocks], [b.source for b in self.chat.blocks])


class HeaderTests(SameNameApi):
    """The system header warns about " #n" names only when the chat has one."""

    LINE = "are told apart by a number"

    def preview(self, fragments, chat=None):
        from codeveil.chat.api import preview_turn_api
        result = preview_turn_api(chat or self.chat, "review", fragments)
        self.assertTrue(result.ok, result.error)
        return result.system

    def test_present_with_a_numbered_block_and_generic(self):
        system = self.preview(self.fragments())
        self.assertEqual(system.count(self.LINE), 1)
        self.assertIn("Cls1.kt, Cls1.kt #2 and Cls1.kt #3 are different files", system)
        # The line names no alias of the chat and nothing real.
        line = [x for x in system.splitlines() if self.LINE in x][0]
        for secret in SECRETS + (NAME, "ItemDiffCallback", "groups", "stages"):
            self.assertNotIn(secret, system)
        self.assertEqual(re.findall(r"\S+ #\d", line), ["Cls1.kt #2", "Cls1.kt #3"])

    def test_three_same_name_blocks_send_the_line_once(self):
        third = Fragment(NAME, GROUPS_CODE.replace("groups", "rewards"),
                         label="rewards/adapter", source=src("rewards", "adapter"))
        with mock.patch("codeveil.chat.template._message", wraps=template._message) as spy:
            system = self.preview(self.fragments() + [third])
        self.assertEqual(system.count(self.LINE), 1)
        asked = [c.args[1] for c in spy.call_args_list]
        self.assertEqual(asked.count("prompt.extra.sameNameFiles"), 1)

    def test_extra_lines_keep_their_order(self):
        from codeveil.core.mapping import Mapping

        mapping = Mapping()
        mapping.ensure_resource("id", "title_view")
        text = template.load_api_system(["kotlin", "xml/android"], mapping=mapping,
                                        same_names=True)
        self.assertLess(text.index("res_id_N"), text.index(self.LINE))
        self.assertEqual(text.count(self.LINE), 1)

    def test_english_fallback_when_the_key_is_missing(self):
        with mock.patch("codeveil.i18n.catalog.Catalog.raw", return_value=None):
            text = template.load_api_system(["kotlin"], same_names=True)
        self.assertIn(template.FILL_FALLBACKS["prompt.extra.sameNameFiles"], text)
        from codeveil.i18n import load_language
        self.assertEqual(template.FILL_FALLBACKS["prompt.extra.sameNameFiles"],
                         load_language("en").raw("prompt.extra.sameNameFiles"))

    def test_absent_for_a_single_file(self):
        self.assertNotIn(self.LINE, self.preview([self.fragments()[0]]))

    def test_absent_for_two_different_names(self):
        fragments = [Fragment(NAME, GROUPS_CODE), Fragment("Other.kt", "class Other")]
        self.assertNotIn(self.LINE, self.preview(fragments))

    def test_absent_after_the_numbered_block_is_deleted(self):
        fake = self.echo()
        self.assertTrue(self.send(fake, "first", self.fragments()).ok)
        self.assertTrue(self.chat.blocks[1].file_alias.endswith(" #2"))
        self.chat.blocks[1].deleted = True
        self.assertNotIn(self.LINE, self.preview([Fragment("Other.kt", "class Other")]))

    def test_present_when_the_numbered_block_comes_from_this_send(self):
        fake = self.echo()
        self.assertTrue(self.send(fake, "first", [self.fragments()[0]]).ok)
        self.assertNotIn(self.LINE, fake.received[0]["body"]["messages"][0]["content"])
        self.assertIn(self.LINE, self.preview([self.fragments()[1]]))
        result = self.send(fake, "second", [self.fragments()[1]])
        self.assertTrue(result.ok, result.error)
        self.assertIn(self.LINE, fake.received[1]["body"]["messages"][0]["content"])

    def test_spanish_line(self):
        from codeveil.i18n import load_language

        spanish = load_language("es")
        text = template.load_api_system(["kotlin"], "es", same_names=True)
        self.assertIn(spanish.t("prompt.extra.sameNameFiles"), text)
        self.assertNotIn(spanish.t("prompt.extra.sameNameFiles"),
                         template.load_api_system(["kotlin"], "es"))


class RestoreTests(unittest.TestCase):
    def test_without_labels_nothing_changes(self):
        from codeveil.core.mapping import Mapping
        from codeveil.chat.response import BlockContext
        mapping = Mapping()
        alias = mapping.ensure_symbol("Thing", "class")
        mapping.ensure_file("Thing.kt", alias + ".kt")
        text = "See %s.kt now." % alias
        plain = restore_response(text, mapping, BlockContext())
        self.assertEqual(plain["segments"][0]["text"], "See Thing.kt now.")


if __name__ == "__main__":
    unittest.main()
