"""Send walk-through through the server.

The tool server in a thread (port 0) and a local fake provider; it is
checked that the preview matches what is sent, that what is served is
restored and that the API key appears in no output.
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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import CODE, KEY, MESSAGE, REAL_NAMES, FakeProvider, config_for  # noqa: E402

from codeveil.errors import ErrorCode  # noqa: E402
from codeveil.web.server import create_server  # noqa: E402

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
        os.makedirs(self.home)
        with open(os.path.join(self.home, "api_key_fake.txt"), "w", encoding="utf-8") as handle:
            handle.write(KEY)
        self.fake = FakeProvider()
        self.addCleanup(self.fake.close)
        config = config_for(self.fake)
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

        configuration = self.get("/api/config")
        self.assertNotIn("baseURL", json.dumps(configuration))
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


if __name__ == "__main__":
    unittest.main()
