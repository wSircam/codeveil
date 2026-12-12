"""Usage log (usage.py) and service.usage_summary."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import AI_RESPONSE, INPUT_DOC, FakeProvider  # noqa: E402
from test_service import BaseService  # noqa: E402

from codeveil.usage import USAGE_FILE, UsageLog  # noqa: E402


def turn(role, meta, at="2026-01-01T00:00:00Z"):
    return SimpleNamespace(role=role, meta=meta, at=at)


class UsageLogTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name

    def test_record_and_summary(self):
        log = UsageLog(self.home)
        self.assertTrue(log.record("p", "m1", {"input": 100, "output": 10}))
        self.assertTrue(log.record("p", "m2", {"input": 5, "output": 1}, "title"))
        self.assertTrue(log.record("p", "m1", {"input": 50, "output": 5}))
        self.assertFalse(log.record("p", "m1", {"input": -1, "output": 5}))
        self.assertFalse(log.record("p", "m1", None))
        summary = log.summary()
        self.assertEqual(summary["total"], {"calls": 3, "input": 155, "output": 16})
        self.assertEqual([(r["model"], r["calls"], r["input"]) for r in summary["models"]],
                         [("m1", 2, 150), ("m2", 1, 5)])
        self.assertTrue(summary["since"])
        with open(os.path.join(self.home, USAGE_FILE), encoding="utf-8") as handle:
            text = handle.read()
        self.assertNotIn("message", text)

    def test_days_and_months_newest_first(self):
        log = UsageLog(self.home)
        log.entries()
        stamps = ["2026-10-03T12:00:00Z", "2026-11-20T12:00:00Z", "2026-11-20T13:00:00Z"]
        log._append_locked([{"at": at, "provider": "p", "model": "m", "kind": "send",
                             "input": 10, "output": 1} for at in stamps])
        summary = log.summary()
        self.assertEqual([(d["period"], d["calls"], d["input"]) for d in summary["days"]],
                         [("2026-11-20", 2, 20), ("2026-10-03", 1, 10)])
        self.assertEqual([(m["period"], m["calls"]) for m in summary["months"]],
                         [("2026-11", 2), ("2026-10", 1)])

    def test_seeds_once_from_the_saved_chats(self):
        chat = SimpleNamespace(turns=[
            turn("message", {"tokens_title": {"input": 3, "output": 1}}),
            turn("response", {"provider": "p", "model": "m", "tokens": {"input": 10, "output": 2}}),
            turn("response", {"provider": "p", "model": "m"}),
        ], discarded_tokens={"input": 7, "output": 1}, updated="2026-01-02T00:00:00Z")
        calls = []

        def source():
            calls.append(1)
            return [chat]

        log = UsageLog(self.home, source)
        self.assertEqual(log.summary()["total"], {"calls": 3, "input": 20, "output": 4})
        log.record("p", "m", {"input": 1, "output": 1})
        self.assertEqual(log.summary()["total"]["calls"], 4)
        self.assertEqual(len(calls), 1)

    def test_broken_lines_are_skipped(self):
        log = UsageLog(self.home)
        log.record("p", "m", {"input": 1, "output": 1})
        with open(log.path, "a", encoding="utf-8") as handle:
            handle.write("not json\n" + json.dumps({"input": "x", "output": 1}) + "\n")
        self.assertEqual(log.summary()["total"]["calls"], 1)


class UsageProvider(FakeProvider):
    def response(self):
        status, data = super().response()
        if status == 200 and isinstance(data, dict):
            data["usage"] = {"prompt_tokens": 120, "completion_tokens": 30}
        return status, data


class ServiceUsageTest(BaseService):
    def test_sends_are_logged_and_survive_deleting_the_chat(self):
        self.use(UsageProvider())
        chat = self.chat()
        self.assertEqual(self.service.usage_summary()["total"]["calls"], 0)
        self.assertTrue(self.service.send(chat["id"], INPUT_DOC)["ok"])
        self.assertTrue(self.service.send(chat["id"], {"message": "more", "fragments": []})["ok"])
        summary = self.service.usage_summary()
        self.assertEqual(summary["total"], {"calls": 2, "input": 240, "output": 60})
        self.assertEqual(summary["models"][0]["provider"], "fake")
        self.service.delete_chat(chat["id"])
        self.assertEqual(self.service.usage_summary()["total"]["calls"], 2)
        self.assertTrue(AI_RESPONSE)


if __name__ == "__main__":
    unittest.main()
