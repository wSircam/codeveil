"""Api mode walk-through through the server.

The tool server in a thread (port 0) and a local fake provider; it is
checked that the preview matches what is sent, that what is served is
restored, that the API key appears in no output and that an api chat
writes nothing to workspace_root.
"""

from __future__ import annotations

import contextlib
import http.client
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import CODE, KEY, MESSAGE, REAL_NAMES, FakeProvider, config_for  # noqa: E402

from codeveil.errors import ErrorCode  # noqa: E402
from codeveil.server import create_server  # noqa: E402

INPUT_DOC = {
    "message": MESSAGE,
    "fragments": [{"filename": "PetRepository.kt", "label": "", "code": CODE, "mode": "auto"}],
    "provider": "fake",
    "model": "model-one",
}


class BaseServerApi(unittest.TestCase):
    """Tool server and fake provider in threads."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = os.path.join(tmp.name, "home")
        self.workspace = os.path.join(tmp.name, "ai", "codeveil")
        os.makedirs(self.home)
        with open(os.path.join(self.home, "api_key_fake.txt"), "w", encoding="utf-8") as handle:
            handle.write(KEY)
        self.fake = FakeProvider()
        self.addCleanup(self.fake.close)
        config = config_for(self.fake)
        config["workspace_root"] = self.workspace
        self.output = io.StringIO()
        with contextlib.redirect_stdout(self.output), contextlib.redirect_stderr(self.output):
            self.server = create_server(self.home, config, port=0)
        # Short poll_interval: shutdown() waits one polling cycle (0.5 s by default).
        threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        ).start()
        # Cleanups run in reverse order: shutdown first, then close.
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.responses = ""

    def post(self, path, body, expected=200):
        data = json.dumps(body).encode("utf-8")
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=20)
        try:
            with contextlib.redirect_stdout(self.output), contextlib.redirect_stderr(self.output):
                connection.request("POST", path, body=data, headers={
                    "X-Token": self.server.app.token,
                    "Content-Type": "application/json",
                    "Content-Length": str(len(data)),
                })
                response = connection.getresponse()
                text = response.read().decode("utf-8")
        finally:
            connection.close()
        self.responses += text
        self.assertEqual(response.status, expected, text)
        return json.loads(text)

    def get(self, path):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=20)
        try:
            connection.request("GET", path, headers={"X-Token": self.server.app.token})
            text = connection.getresponse().read().decode("utf-8")
        finally:
            connection.close()
        self.responses += text
        return json.loads(text)


class TestApiWalkthrough(BaseServerApi):
    def test_walkthrough(self):
        chat = self.post("/api/chats", {"title": "t", "goal": "improve findPets", "terms": []})
        self.assertEqual(chat["mode"], "api")
        path = "/api/chats/%s/" % chat["id"]
        preview = self.post(path + "preview", INPUT_DOC)
        self.assertTrue(preview["ok"], preview)
        sent = self.post(path + "send", INPUT_DOC)
        self.assertTrue(sent["ok"], sent)
        body = self.fake.received[0]["body"]
        self.assertEqual(body["messages"][1:], preview["messages"])
        for name in REAL_NAMES:
            self.assertNotIn(name, self.fake.received[0]["raw"])

        view = self.get("/api/chats/" + chat["id"])
        code = [s for s in view["turns"][1]["segments"] if s["type"] == "code"][0]
        self.assertIn("findPets", code["code"])
        self.assertIn("NEW_age", view["new_pending"])
        self.assertIsNone(view["workspace_path"])

        rebuilt = self.post(path + "rebuild", {"message": "", "fragments": []})
        self.assertTrue(rebuilt["ok"], rebuilt)
        self.assertEqual([m["role"] for m in self.fake.received[1]["body"]["messages"]],
                         ["system", "user"])
        view = self.get("/api/chats/" + chat["id"])
        self.assertTrue(view["turns"][2]["rebuild"])

        configuration = self.get("/api/config")
        self.assertNotIn("baseURL", json.dumps(configuration))
        self.assertFalse(os.path.exists(self.workspace))
        self.assertNotIn(KEY, self.responses)
        self.assertNotIn(KEY, self.output.getvalue())
        with open(os.path.join(self.home, "chats", chat["id"] + ".json"), encoding="utf-8") as h:
            self.assertNotIn(KEY, h.read())

    def test_provider_error_is_returned_verbatim(self):
        self.fake.mode = "401"
        chat = self.post("/api/chats", {"title": "t", "goal": "g", "terms": []})
        result = self.post("/api/chats/%s/send" % chat["id"], INPUT_DOC)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], {
            "code": ErrorCode.PROVIDER_ERROR,
            "status": 401,
            "message": json.dumps({"error": {"message": "invalid key " + KEY}}),
        })


class TestForcedRebuild(BaseServerApi):
    """Rebuild context with leaks: it can be forced with force, just like
    send; a round-trip failure never can."""

    WITH_LEAK = {"message": "look at https://example.com/x", "fragments": [],
                 "provider": "fake", "model": "model-one"}

    def chat_with_one_turn(self):
        chat = self.post("/api/chats", {"title": "t", "goal": "improve findPets", "terms": []})
        path = "/api/chats/%s/" % chat["id"]
        self.assertTrue(self.post(path + "send", INPUT_DOC)["ok"])
        return chat["id"], path

    def test_leaks_without_and_with_force(self):
        chat_id, path = self.chat_with_one_turn()
        without = self.post(path + "rebuild", self.WITH_LEAK)
        self.assertFalse(without["ok"])
        self.assertEqual(without["error"]["code"], ErrorCode.LEAKS_DETECTED)
        self.assertTrue(without["report"]["errors"])
        self.assertEqual(len(self.fake.received), 1)
        self.assertEqual(len(self.get("/api/chats/" + chat_id)["turns"]), 2)

        forced = self.post(path + "rebuild", dict(self.WITH_LEAK, force=True))
        self.assertTrue(forced["ok"], forced)
        self.assertEqual(len(self.fake.received), 2)
        self.assertEqual([m["role"] for m in self.fake.received[1]["body"]["messages"]],
                         ["system", "user"])
        view = self.get("/api/chats/" + chat_id)
        self.assertTrue(view["turns"][2]["rebuild"])
        self.assertNotIn(KEY, self.responses)

    def test_round_trip_cannot_be_forced(self):
        _, path = self.chat_with_one_turn()
        with mock.patch("codeveil.api.check_roundtrip", return_value="round trip failed"):
            error = self.post(path + "rebuild", dict(INPUT_DOC, force=True), expected=400)
        self.assertEqual(error["error"]["code"], ErrorCode.ROUNDTRIP_FAILED)
        self.assertEqual(len(self.fake.received), 1)


if __name__ == "__main__":
    unittest.main()
