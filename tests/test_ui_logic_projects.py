"""Projects view rules: tree rows, breadcrumbs, move targets, delete counts."""

from __future__ import annotations

import unittest

from codeveil.ui_logic import projects as rules

PROJECTS = [
    {"id": "p_b", "name": "bank", "subprojects": [
        {"id": "s_z", "name": "Zeta"}, {"id": "s_a", "name": "alpha"}]},
    {"id": "p_a", "name": "Acme", "subprojects": []},
]


def chat(chat_id, project=None, sub=None, archived=False, updated="2026-12-01T10:00:00"):
    return {"id": chat_id, "title": chat_id, "status": "archived" if archived else "active",
            "updated": updated, "archived_at": updated if archived else None,
            "project_id": project, "subproject_id": sub}


CHATS = [
    chat("c1", "p_b", "s_a", updated="2026-12-02T10:00:00"),
    chat("c2", "p_b", "s_a", updated="2026-12-03T10:00:00"),
    chat("c3", "p_b"),
    chat("c4", "p_b", archived=True),
    chat("c5"),
    chat("c6", "p_b", "s_z", archived=True),
]


class TreeTests(unittest.TestCase):
    def ids(self, rows):
        return [(r["kind"], r["id"], r["depth"]) for r in rows]

    def test_collapsed_by_default(self):
        rows = rules.build_tree(PROJECTS, CHATS, {})
        self.assertEqual(self.ids(rows), [("project", "p_a", 0), ("project", "p_b", 0)])
        self.assertEqual(rows[1]["count"], 3)
        self.assertEqual(rows[0]["count"], 0)

    def test_open_project_and_subproject(self):
        rows = rules.build_tree(PROJECTS, CHATS, {"p_b": True, "s_a": True})
        self.assertEqual(self.ids(rows), [
            ("project", "p_a", 0),
            ("project", "p_b", 0),
            ("subproject", "s_a", 1),
            ("chat", "c2", 2),
            ("chat", "c1", 2),
            ("subproject", "s_z", 1),
            ("chat", "c3", 1),
            ("archived", "p_b:archived", 1),
        ])
        archived = rows[-1]
        self.assertEqual(archived["count"], 1)
        self.assertFalse(archived["expanded"])

    def test_open_archived_group(self):
        rows = rules.build_tree(PROJECTS, CHATS, {"p_b": True, "s_z": True,
                                                  "s_z:archived": True})
        ids = self.ids(rows)
        at = ids.index(("archived", "s_z:archived", 2))
        self.assertEqual(ids[at + 1], ("chat", "c6", 3))

    def test_no_projects(self):
        self.assertEqual(rules.build_tree([], CHATS, {}), [])


class TextTests(unittest.TestCase):
    def test_breadcrumb(self):
        sep = rules.SEPARATOR
        self.assertEqual(rules.breadcrumb("p_b", "s_a", PROJECTS), "bank" + sep + "alpha")
        self.assertEqual(rules.breadcrumb("p_b", None, PROJECTS), "bank")
        self.assertEqual(rules.breadcrumb("p_gone", "s_a", PROJECTS), "")
        self.assertEqual(rules.breadcrumb(None, None, PROJECTS), "")

    def test_move_targets(self):
        targets = rules.move_targets(PROJECTS)
        self.assertEqual([(t["projectId"], t["subprojectId"], t["depth"]) for t in targets], [
            ("", "", 0), ("p_a", "", 0), ("p_b", "", 0), ("p_b", "s_a", 1), ("p_b", "s_z", 1)])

    def test_delete_counts(self):
        self.assertEqual(rules.delete_counts(CHATS, "p_b"), 5)
        self.assertEqual(rules.delete_counts(CHATS, "p_b", "s_a"), 2)
        self.assertEqual(rules.delete_counts(CHATS, "p_a"), 0)


if __name__ == "__main__":
    unittest.main()
