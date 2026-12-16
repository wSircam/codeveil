"""Pending NEW_ names grouped for the Names tab (ui_logic.new_names)."""

import unittest

from codeveil.ui_logic.new_names import group_new_names


def block(filename, label="", source=None, deleted=False):
    return {"filename_real": filename, "label": label, "source": source, "deleted": deleted}


class GroupNewNamesTest(unittest.TestCase):
    def test_names_go_under_their_first_place_and_its_group(self):
        blocks = [block("Repo.kt"), block("Api.kt", source="/src/Api.kt"),
                  block("Screen.kt", "search/ui", "/src/search/ui/Screen.kt"),
                  block("Cache.kt", "head/core")]
        pending = {
            "NEW_a": ["Repo.kt", "Api.kt"],
            "NEW_b": ["Api.kt"],
            "NEW_c": ["search/ui/Screen.kt"],
            "NEW_d": ["Cache.kt"],
            "NEW_e": ["NEW_Filter.kt"],
            "NEW_f": ["mentioned in response 2"],
        }
        groups = group_new_names(pending, blocks, {"NEW_a": "class"})
        self.assertEqual([g["group"] for g in groups],
                         ["snippet", "file", "folder", "pr", "responses"])
        snippet = groups[0]
        self.assertEqual(snippet["count"], 1)
        self.assertEqual(snippet["files"], [{"place": "Repo.kt", "names": [
            {"name": "NEW_a", "kind": "class", "also": ["Api.kt"]}]}])
        self.assertEqual(groups[1]["files"][0]["names"][0]["name"], "NEW_b")
        responses = groups[4]
        self.assertEqual(responses["count"], 2)
        self.assertEqual([f["place"] for f in responses["files"]],
                         ["NEW_Filter.kt", "mentioned in response 2"])

    def test_empty_groups_and_deleted_blocks_are_left_out(self):
        self.assertEqual(group_new_names({}, [block("A.kt")]), [])
        groups = group_new_names({"NEW_a": ["A.kt"]}, [block("A.kt", deleted=True)])
        self.assertEqual([g["group"] for g in groups], ["responses"])

    def test_names_of_one_file_stay_together_in_order(self):
        groups = group_new_names({"NEW_b": ["A.kt"], "NEW_a": ["A.kt"]}, [block("A.kt")])
        self.assertEqual([n["name"] for n in groups[0]["files"][0]["names"]], ["NEW_b", "NEW_a"])


if __name__ == "__main__":
    unittest.main()
