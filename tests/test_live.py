"""Live reasoning and response (SSE streaming).

- SSE parser (provider_stream.SSEReader) and the openai and anthropic
  accumulators, with the bytes split at any point.
- Incremental restoration (live.LiveStream): no alias reaches the page
  even if the stream is split at any character.
- Reasoning request in the body (reasoning_effort / thinking).
- /send?stream=1 endpoint with a fake SSE provider.
"""

from __future__ import annotations

import http.client
import json
import os
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import (  # noqa: E402
    CODE, KEY, REAL_NAMES, AI_RESPONSE, BaseApi, FakeProvider, config_for,
)
from test_api_server import INPUT_DOC, BaseServerApi  # noqa: E402

from codeveil import provider as prov  # noqa: E402
from codeveil.api import send_turn_api  # noqa: E402
from codeveil.errors import ErrorCode  # noqa: E402
from codeveil.folder_mode import Fragment  # noqa: E402
from codeveil.live import LiveStream, safe_prefix  # noqa: E402
from codeveil.provider_stream import (  # noqa: E402
    SSEReader, close_result, state_for, call_live,
)
from codeveil.response import restore_response  # noqa: E402
from codeveil.restore import WORD_RE, _alias_tables, restore_prose  # noqa: E402
from codeveil.server import STATIC_FILES, WEB_DIR  # noqa: E402
from i18n_dicts import node_prelude  # noqa: E402


def sse_openai(content, reasoning="", usage=True, done=True, crlf=False):
    """openai SSE bytes: reasoning and text in pieces of 5."""
    lines = []
    for i in range(0, len(reasoning), 5):
        lines.append({"choices": [{"delta": {"reasoning_content": reasoning[i:i + 5]}}]})
    for i in range(0, len(content), 5):
        lines.append({"choices": [{"delta": {"content": content[i:i + 5]}}]})
    if usage:
        lines.append({"choices": [], "usage": {"prompt_tokens": 11, "completion_tokens": 7}})
    newline = "\r\n" if crlf else "\n"
    text = ": comment" + newline + newline
    text += "".join("data: " + json.dumps(x) + newline + newline for x in lines)
    if done:
        text += "data: [DONE]" + newline + newline
    return text.encode("utf-8")


def sse_anthropic(content, reasoning="", done=True):
    events = [
        {"type": "message_start", "message": {"usage": {
            "input_tokens": 10, "cache_read_input_tokens": 5, "output_tokens": 1}}},
    ]
    index = 0
    if reasoning:
        events.append({"type": "content_block_start", "index": 0,
                       "content_block": {"type": "thinking", "thinking": ""}})
        for i in range(0, len(reasoning), 4):
            events.append({"type": "content_block_delta", "index": 0,
                           "delta": {"type": "thinking_delta", "thinking": reasoning[i:i + 4]}})
        index = 1
    events.append({"type": "content_block_start", "index": index,
                   "content_block": {"type": "text", "text": ""}})
    for i in range(0, len(content), 4):
        events.append({"type": "content_block_delta", "index": index,
                       "delta": {"type": "text_delta", "text": content[i:i + 4]}})
    events.append({"type": "message_delta", "usage": {"output_tokens": 7}})
    if done:
        events.append({"type": "message_stop"})
    return "".join("event: %s\ndata: %s\n\n" % (e["type"], json.dumps(e))
                   for e in events).encode("utf-8")


def process(kind, raw, cuts):
    """Feeds the parser with raw split at cuts; (result, deltas)."""
    deltas = {"text": "", "reasoning": ""}

    def on_delta(kind_, piece):
        deltas[kind_] += piece

    state = state_for(kind, on_delta)
    reader = SSEReader()
    previous = 0
    for cut in list(cuts) + [len(raw)]:
        for name, data in reader.feed(raw[previous:cut]):
            state.event(name, data)
        previous = cut
    for name, data in reader.finish():
        state.event(name, data)
    return close_result(state), deltas


class TestSSEParser(unittest.TestCase):
    def test_openai_split_at_every_byte(self):
        content = "Hello world, here goes \u00f1 and more."
        raw = sse_openai(content, reasoning="thinking a while")
        expected = (content, {"input": 11, "output": 7}, "thinking a while")
        for cut in range(len(raw) + 1):
            result, deltas = process("openai", raw, [cut])
            self.assertEqual(result, expected, cut)
            self.assertEqual(deltas["text"], expected[0])
            self.assertEqual(deltas["reasoning"], expected[2])
        result, _ = process("openai", raw, range(len(raw)))
        self.assertEqual(result, expected)

    def test_openai_crlf_and_without_usage(self):
        result, _ = process("openai", sse_openai("abc", usage=False, crlf=True), [7, 30])
        self.assertEqual(result, ("abc", None, None))

    def test_initial_think_split_at_any_point(self):
        content = "  <think>doubting fn1</think>\n\nFinal answer"
        raw = sse_openai(content)
        for cut in range(len(raw) + 1):
            (text, _, reasoning), deltas = process("openai", raw, [cut])
            self.assertEqual((text, reasoning), ("Final answer", "doubting fn1"))
            self.assertEqual(deltas["reasoning"], "doubting fn1")
            self.assertEqual(deltas["text"], "Final answer")

    def test_non_initial_think_stays_in_the_text(self):
        (text, _, reasoning), deltas = process("openai", sse_openai("hello <think>x</think>"), [])
        self.assertEqual((text, reasoning), ("hello <think>x</think>", None))
        self.assertEqual(deltas["text"], text)

    def test_anthropic_split_at_every_byte(self):
        raw = sse_anthropic("Text of the response", reasoning="analyzing this")
        expected = ("Text of the response", {"input": 15, "output": 7}, "analyzing this")
        for cut in range(0, len(raw) + 1, 3):
            result, deltas = process("anthropic", raw, [cut, cut + 1])
            self.assertEqual(result, expected, cut)
            self.assertEqual(deltas["reasoning"], "analyzing this")

    def test_mid_stream_error_is_passed_through_verbatim(self):
        raw = sse_openai("abc", done=False, usage=False) + b'data: {"error": {"message": "x"}}\n\n'
        with self.assertRaises(prov.ProviderError) as ctx:
            process("openai", raw, [3])
        self.assertEqual(ctx.exception.code, ErrorCode.PROVIDER_ERROR)
        self.assertEqual(ctx.exception.payload()["message"], '{"error": {"message": "x"}}')
        raw = sse_anthropic("abc", done=False) + b'event: error\ndata: {"type": "error"}\n\n'
        with self.assertRaises(prov.ProviderError):
            process("anthropic", raw, [])

    def test_broken_json_and_empty_response(self):
        with self.assertRaises(prov.ProviderError) as ctx:
            process("openai", b"data: {not json\n\n", [])
        self.assertEqual(ctx.exception.code, ErrorCode.PROVIDER_INVALID_RESPONSE)
        with self.assertRaises(prov.ProviderError) as ctx:
            process("openai", sse_openai(""), [])
        self.assertEqual(ctx.exception.code, ErrorCode.PROVIDER_EMPTY_RESPONSE)


class TestIncrementalRestoration(BaseApi):
    def mapping(self):
        fake = self.provider()
        self.assertTrue(self.send(fake).ok)
        return self.chat.mapping

    def aliases(self, mapping):
        symbols, terms, strings = _alias_tables(mapping)
        real = set(symbols.values()) | set(terms.values())
        return (set(symbols) | set(terms) | set(strings)) - real

    def run_stream(self, mapping, kind, text, cuts):
        view = {"text": "", "reasoning": ""}
        aliases = self.aliases(mapping)

        def emit(kind_, data):
            view[kind_] = data["full"] if "full" in data else view[kind_] + data["append"]
            leaked = set(WORD_RE.findall(view[kind_])) & aliases
            self.assertFalse(leaked, (cuts, view[kind_]))

        live = LiveStream(mapping, emit, interval=0)
        previous = 0
        for cut in list(cuts) + [len(text)]:
            live.delta(kind, text[previous:cut])
            previous = cut
        live.finish()
        return view[kind]

    def test_response_split_at_every_point(self):
        mapping = self.mapping()
        final = restore_response(AI_RESPONSE, mapping)["text"]
        self.assertIn("PetRepository", final)
        for cut in range(len(AI_RESPONSE) + 1):
            self.assertEqual(self.run_stream(mapping, "text", AI_RESPONSE, [cut]), final)
        self.assertEqual(self.run_stream(mapping, "text", AI_RESPONSE,
                                         range(len(AI_RESPONSE))), final)

    def test_reasoning_split_at_every_point(self):
        mapping = self.mapping()
        reasoning = "reviewing Cls1 and fn1, then STR_1 and prop1"
        final = restore_prose(reasoning, mapping).text
        for cut in range(len(reasoning) + 1):
            self.assertEqual(self.run_stream(mapping, "reasoning", reasoning, [cut, cut + 2]), final)

    def test_safe_prefix(self):
        self.assertEqual(safe_prefix("use Cls"), "use ")
        self.assertEqual(safe_prefix("use Cls1."), "use Cls1.")
        self.assertEqual(safe_prefix(""), "")


class TestReasoningRequest(unittest.TestCase):
    def target(self, kind, effort, max_tokens=4096):
        return prov.Target(name="p", type=kind, base_url="https://x.test", model="m",
                           timeout=5, max_tokens=max_tokens, reasoning_effort=effort)

    def body(self, target, stream=False):
        return json.loads(prov.build_request(target, "k", "s", [], stream=stream)[2])

    def test_openai(self):
        self.assertNotIn("reasoning_effort", self.body(self.target("openai", "default")))
        for effort in ("low", "medium", "high"):
            self.assertEqual(self.body(self.target("openai", effort))["reasoning_effort"], effort)
        with_stream = self.body(self.target("openai", "default"), stream=True)
        self.assertTrue(with_stream["stream"])
        self.assertEqual(with_stream["stream_options"], {"include_usage": True})

    def test_anthropic(self):
        self.assertNotIn("thinking", self.body(self.target("anthropic", "default")))
        for effort, budget in (("low", 1024), ("medium", 4096), ("high", 16384)):
            body = self.body(self.target("anthropic", effort))
            self.assertEqual(body["thinking"], {"type": "enabled", "budget_tokens": budget})
            self.assertGreater(body["max_tokens"], budget)
        body = self.body(self.target("anthropic", "low", max_tokens=8000))
        self.assertEqual(body["max_tokens"], 8000)
        self.assertTrue(self.body(self.target("anthropic", "low"), stream=True)["stream"])

    def test_resolve_reads_the_model(self):
        config = {"providers": [{"name": "p", "type": "openai", "baseURL": "https://x.test",
                                 "models": [{"id": "m", "reasoning_display": "live",
                                             "reasoning_effort": "high"}, {"id": "n"}]}]}
        target = prov.resolve(config, "p", "m")
        self.assertEqual((target.reasoning_display, target.reasoning_effort), ("live", "high"))
        target = prov.resolve(config, "p", "n")
        self.assertEqual((target.reasoning_display, target.reasoning_effort),
                         ("final", "default"))


class TestError400(BaseApi):
    def test_400_is_passed_through_verbatim(self):
        fake = self.provider()
        fake.response = lambda: (400, {"error": {"message": "unknown field"}})
        for effort in ("high", "default"):
            config = config_for(fake)
            config["providers"][0]["models"][0]["reasoning_effort"] = effort
            result = send_turn_api(self.chat, "hello", [Fragment("PetRepository.kt", CODE)],
                                   None, config, self.home, store=self.store)
            self.assertFalse(result.ok)
            self.assertEqual(result.error, {
                "code": ErrorCode.PROVIDER_ERROR, "status": 400,
                "message": json.dumps({"error": {"message": "unknown field"}}),
            })
        self.assertEqual(self.chat.turns, [])


class SSEProvider(FakeProvider):
    """Fake provider that answers in SSE when asked for a stream."""

    def __init__(self, kind="openai", reasoning="reviewing Cls1 and fn1", cut=None, error=False):
        super().__init__(kind=kind)
        self.reasoning, self.cut, self.error = reasoning, cut, error

    def response(self):
        status, data = super().response()
        if self.kind == "openai" and status == 200:
            data["choices"][0]["message"]["reasoning_content"] = self.reasoning
        return status, data

    def stream(self, body):
        if not body.get("stream"):
            return None
        if self.kind == "anthropic":
            raw = sse_anthropic(AI_RESPONSE, reasoning=self.reasoning)
        else:
            raw = sse_openai(AI_RESPONSE, reasoning=self.reasoning)
        if self.error:
            half = raw[:len(raw) // 2]
            return [half[:half.rfind(b"\n\n") + 2], b'data: {"error": {"message": "x"}}\n\n']
        if self.cut is not None:
            raw = raw[:self.cut]
        return [raw[i:i + 97] for i in range(0, len(raw), 97)]


class TestCallLive(BaseApi):
    def test_same_as_without_streaming(self):
        for kind in ("openai", "anthropic"):
            fake = SSEProvider(kind=kind)
            self.addCleanup(fake.close)
            target = prov.resolve(config_for(fake), "fake", "model-one")
            deltas = []
            text, usage, reasoning = call_live(target, KEY, "s", [{"role": "user", "content": "x"}],
                                               lambda t, p: deltas.append((t, p)))
            self.assertEqual((text, reasoning), (AI_RESPONSE, "reviewing Cls1 and fn1"))
            self.assertIsNotNone(usage)
            self.assertTrue(deltas)
            self.assertTrue(fake.received[-1]["body"]["stream"])

    def test_provider_that_ignores_stream(self):
        fake = self.provider()
        target = prov.resolve(config_for(fake), "fake", "model-one")
        deltas = []
        text, _, _ = call_live(target, KEY, "s", [], lambda t, p: deltas.append((t, p)))
        self.assertEqual(text, AI_RESPONSE)
        self.assertEqual(deltas, [("text", AI_RESPONSE)])


def live_config(fake, display="live"):
    config = config_for(fake)
    config["providers"][0]["models"][0]["reasoning_display"] = display
    return config


class BaseLiveServer(BaseServerApi):
    def setUp(self):
        super().setUp()
        self.fake.close()
        self.use(SSEProvider())

    def use(self, fake, display="live"):
        self.fake = fake
        self.addCleanup(fake.close)
        config = live_config(fake, display)
        config["workspace_root"] = self.workspace
        self.server.app.config = config

    def chat(self):
        return self.post("/api/chats", {"title": "t", "goal": "improve findPets", "terms": []})

    def live(self, chat_id, action="send", body=INPUT_DOC):
        data = json.dumps(body).encode("utf-8")
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=20)
        try:
            connection.request("POST", "/api/chats/%s/%s?stream=1" % (chat_id, action), body=data,
                               headers={"X-Token": self.server.app.token,
                                        "Content-Type": "application/json"})
            response = connection.getresponse()
            content_type = response.getheader("Content-Type")
            text = response.read().decode("utf-8")
        finally:
            connection.close()
        self.responses += text
        if "ndjson" not in content_type:
            return response.status, json.loads(text)
        return response.status, [json.loads(line) for line in text.splitlines() if line]


class TestLiveEndpoint(BaseLiveServer):
    def view(self, events, kind):
        text = ""
        for event in events:
            if event["event"] == kind:
                text = event["full"] if "full" in event else text + event["append"]
        return text

    def test_events_done_and_saving(self):
        chat = self.chat()
        status, events = self.live(chat["id"])
        self.assertEqual(status, 200)
        self.assertEqual(events[-1]["event"], "done")
        self.assertTrue(events[-1]["result"]["ok"], events[-1])
        self.assertEqual(sum(1 for e in events if e["event"] == "done"), 1)
        reasoning = self.view(events, "reasoning")
        text = self.view(events, "text")
        self.assertIn("PetRepository", reasoning)
        self.assertIn("findPets", text)
        for alias in ("Cls1", "fn1", "fn2", "prop1", "STR_1"):
            self.assertNotIn(alias, json.dumps(events[:-1]))
        body = self.fake.received[0]["body"]
        self.assertTrue(body["stream"])
        for name in REAL_NAMES:
            self.assertNotIn(name, self.fake.received[0]["raw"])
        view = self.get("/api/chats/" + chat["id"])
        self.assertEqual([t["role"] for t in view["turns"]], ["message", "response"])
        self.assertIn("PetRepository", view["turns"][1]["reasoning"])
        self.assertEqual(view["turns"][1]["tokens"], {"input": 11, "output": 7})
        self.assertNotIn(KEY, self.responses)
        self.assertNotIn(KEY, self.output.getvalue())

    def test_mid_stream_error_does_not_change_the_chat(self):
        self.use(SSEProvider(error=True))
        chat = self.chat()
        _, events = self.live(chat["id"])
        done = events[-1]
        self.assertEqual(done["event"], "done")
        self.assertFalse(done["result"]["ok"])
        self.assertEqual(done["result"]["error"]["code"], ErrorCode.PROVIDER_ERROR)
        self.assertEqual(self.get("/api/chats/" + chat["id"])["turns"], [])

    def test_cut_stream_does_not_save(self):
        self.use(SSEProvider(cut=300))
        chat = self.chat()
        _, events = self.live(chat["id"])
        self.assertFalse(events[-1]["result"]["ok"])
        self.assertEqual(events[-1]["result"]["error"]["code"], ErrorCode.PROVIDER_STREAM_CUT)
        self.assertEqual(self.get("/api/chats/" + chat["id"])["turns"], [])

    def test_final_model_does_not_use_streaming(self):
        self.use(SSEProvider(), display="final")
        chat = self.chat()
        _, events = self.live(chat["id"])
        self.assertEqual([e["event"] for e in events], ["done"])
        self.assertTrue(events[0]["result"]["ok"])
        self.assertNotIn("stream", self.fake.received[0]["body"])

    def test_error_before_starting_is_json(self):
        chat = self.chat()
        status, data = self.live(chat["id"], body={"message": "", "fragments": []})
        self.assertEqual(status, 400)
        self.assertEqual(data["error"]["code"], ErrorCode.EMPTY_SEND)

    def test_live_rebuild(self):
        chat = self.chat()
        self.assertTrue(self.live(chat["id"])[1][-1]["result"]["ok"])
        _, events = self.live(chat["id"], "rebuild", {"message": "", "fragments": []})
        self.assertTrue(events[-1]["result"]["ok"], events[-1])
        self.assertTrue(any(e["event"] == "text" for e in events))
        self.assertTrue(self.get("/api/chats/" + chat["id"])["turns"][2]["rebuild"])


class TestHiddenReasoning(BaseLiveServer):
    def test_stored_but_not_shown(self):
        self.use(SSEProvider(), display="final")
        chat = self.chat()
        self.live(chat["id"])
        self.assertIn("reasoning", self.get("/api/chats/" + chat["id"])["turns"][1])
        self.server.app.config["providers"][0]["models"][0]["reasoning_display"] = "hidden"
        view = self.get("/api/chats/" + chat["id"])
        self.assertNotIn("reasoning", view["turns"][1])
        self.assertEqual(view["turns"][1]["role"], "response")


NODE = shutil.which("node")
NODE_SCRIPT = r"""
const fs = require("fs");
const vm = require("vm");
const ctx = {window: {}};
vm.createContext(ctx);
for (const path of process.argv.slice(1)) { vm.runInContext(fs.readFileSync(path, "utf8"), ctx); }
const r = vm.runInContext(`(function () {
  state.config = {providers: [{name: "p", models: [
    {id: "a", reasoning_display: "live"}, {id: "b", reasoning_display: "final"}]}],
    default_model: {provider: "p", model: "a"}};
  return JSON.stringify({
    lines: [splitLines(""), splitLines('{"a":1}\\n{"b"'), splitLines('x\\n\\ny\\n')],
    events: [applyEvent("ab", {append: "c"}), applyEvent("ab", {full: "z"}), applyEvent("ab", {})],
    live: [isLiveModel({provider: "p", model: "a"}), isLiveModel({provider: "p", model: "b"}),
      isLiveModel({provider: null, model: null}), isLiveModel({provider: "q", model: "a"})]
  });
})()`, ctx);
process.stdout.write(r);
"""


class TestLivePageFiles(unittest.TestCase):
    def test_page_links_live_module(self):
        self.assertIn("live.js", STATIC_FILES)
        with open(os.path.join(str(WEB_DIR), "index.html"), encoding="utf-8") as handle:
            html = handle.read()
        self.assertLess(html.index("live.js"), html.index("preview.js"))

    def test_page_reads_the_wire_event_names(self):
        with open(os.path.join(str(WEB_DIR), "live.js"), encoding="utf-8") as handle:
            js = handle.read()
        for text in ('event.event === "done"', 'event.event === "error"',
                     'event.event === "reasoning"', 'event.event === "text"',
                     "event.result", "event.full", "event.append", "?stream=1"):
            self.assertIn(text, js)


@unittest.skipUnless(NODE, "node is not installed")
class TestLivePage(unittest.TestCase):
    def test_pure_functions(self):
        paths = node_prelude() + [os.path.join(str(WEB_DIR), n) for n in ("core.js", "live.js")]
        output = subprocess.run([NODE, "-e", NODE_SCRIPT] + paths, capture_output=True,
                                text=True, timeout=30, check=True)
        r = json.loads(output.stdout)
        self.assertEqual(r["lines"], [
            {"lines": [], "rest": ""},
            {"lines": ['{"a":1}'], "rest": '{"b"'},
            {"lines": ["x", "y"], "rest": ""},
        ])
        self.assertEqual(r["events"], ["abc", "z", "ab"])
        self.assertEqual(r["live"], [True, False, True, False])


if __name__ == "__main__":
    unittest.main()
