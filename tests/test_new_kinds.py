"""Kinds of the pending NEW_ names (views._new_kinds)."""

import unittest
from types import SimpleNamespace

from codeveil.chat.views import _new_kinds


def record(filename, obf_text, deleted=False):
    return SimpleNamespace(filename_real=filename, deleted=deleted,
                           versions=[SimpleNamespace(obf_text=obf_text)])


class NewKindsTest(unittest.TestCase):
    def test_kinds_come_from_blocks_and_response_code(self):
        chat = SimpleNamespace(blocks=[record(
            "Repo.kt", "class NEW_Repo {\n    val NEW_count: Int = 0\n}\n")])
        turns = [{"segments": [
            {"type": "code", "language": "kotlin",
             "code": "fun NEW_load(prop1: String) = NEW_helper(prop1)\n"},
            {"type": "text", "text": "class NEW_Prose"}]}]
        names = ["NEW_Repo", "NEW_count", "NEW_load", "NEW_helper", "NEW_Prose", "NEW_unseen"]
        self.assertEqual(_new_kinds(chat, names, turns), {
            "NEW_Repo": "class", "NEW_count": "property",
            "NEW_load": "function", "NEW_helper": "function"})

    def test_declarations_win_and_constants_are_properties(self):
        chat = SimpleNamespace(blocks=[])
        turns = [{"segments": [
            {"type": "code", "language": "",
             "code": "private var NEW_cachedValue: String? = null\n"
                     "fun Cls1.NEW_reset() { NEW_cachedValue = null }\n"
                     "val x = NEW_RAW_VALUE\nNEW_cachedValue(1)\n"}]}]
        self.assertEqual(_new_kinds(chat, ["NEW_cachedValue", "NEW_reset", "NEW_RAW_VALUE"], turns),
                         {"NEW_cachedValue": "property", "NEW_reset": "function",
                          "NEW_RAW_VALUE": "property"})

    def test_unknown_languages_and_deleted_blocks_give_no_guess(self):
        chat = SimpleNamespace(blocks=[record("notes.txt", "NEW_A()"),
                                       record("A.kt", "class NEW_B", deleted=True)])
        turns = [{"segments": [{"type": "code", "language": "", "code": "NEW_c.x"}]}]
        self.assertEqual(_new_kinds(chat, ["NEW_A", "NEW_B", "NEW_c"], turns), {})
        self.assertEqual(_new_kinds(chat, [], turns), {})


if __name__ == "__main__":
    unittest.main()
