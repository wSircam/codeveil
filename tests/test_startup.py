"""Guided startup: empty state without provider/model/key, disabled box,
guide when everything is ready and `key_configured` in /api/config
(without exposing the key)."""

import json
import os
import re
import shutil
import subprocess
import unittest
from unittest import mock

from codeveil.web.server import STATIC_FILES, WEB_DIR

from i18n_dicts import node_prelude
from test_settings import BaseSettings, provider_payload, settings_payload
from test_api import KEY

NODE = shutil.which("node")


def read_web(name):
    with open(os.path.join(str(WEB_DIR), name), encoding="utf-8") as handle:
        return handle.read()


def function_body(js, name):
    start = re.search(r"(async )?function %s\(" % name, js).start()
    return js[start:js.index("\n}\n", start)]


# startup.js alone (plus i18n), with a minimal DOM: what the tested functions touch.
NODE_SCRIPT = r"""
const fs = require("fs");
const vm = require("vm");
function node(tag) {
  return { tag, children: [], className: "", text: "", disabled: false, placeholder: "",
    appendChild(h) { this.children.push(h); return h; }, addEventListener() {} };
}
const area = node("textarea");
const notice = node("p");
const ctx = {
  console, area, notice,
  state: { config: null, chat: null },
  $: (id) => ({ message: area, "startup-announce": notice, "model-selector": { value: "" } }[id]),
  el: (tag, text, className) => { const n = node(tag); n.text = text || ""; n.className = className || ""; return n; },
  chosenModel: () => ({ provider: null, model: null }),
  openSettings: () => Promise.resolve(),
};
vm.createContext(ctx);
for (const path of process.argv.slice(1)) { vm.runInContext(fs.readFileSync(path, "utf8"), ctx); }
const r = vm.runInContext(`(function () {
  var models = [{ id: "m", name: "M" }];
  var ok = { name: "a", models: models, key_configured: true };
  var noKey = { name: "b", models: models, key_configured: false };
  var empty = { name: "c", models: [], key_configured: true };
  function kind(config, chosen) { return startupDiagnosis(config, chosen).kind; }
  var diag = {
    none: kind(null),
    noProviders: kind({ providers: [] }),
    noModels: kind({ providers: [empty] }),
    noKey: startupDiagnosis({ providers: [noKey], default_model: { provider: "b", model: "m" } }),
    ready: kind({ providers: [ok], default_model: { provider: "a", model: "m" } }),
    old: kind({ providers: [{ name: "a", models: models }] }),
    chosenNoKey: kind({ providers: [ok, noKey], default_model: { provider: "a" } }, { provider: "b" }),
    chosenOk: kind({ providers: [ok, noKey], default_model: { provider: "b" } }, { provider: "a" }),
    missingDefault: kind({ providers: [ok], default_model: { provider: "zz" } }),
    skipsEmpty: startupDiagnosis({ providers: [empty, noKey] }).provider
  };
  var targets = [
    startupSettingsTarget({ kind: "no_providers" }),
    startupSettingsTarget({ kind: "no_models", provider: "c" }),
    startupSettingsTarget({ kind: "no_key", provider: "b" })
  ];
  function box(chat, config) {
    state.chat = chat; state.config = config;
    applyStartupBox();
    return { disabled: area.disabled, placeholder: area.placeholder, notice: notice.textContent };
  }
  var draft = { draft: true, turns: [] };
  var boxes = [
    box(draft, { providers: [] }),
    box(draft, { providers: [noKey] }),
    box(draft, { providers: [ok] }),
    box({ id: "a1", turns: [] }, { providers: [noKey] })
  ];
  state.chat = draft; state.config = { providers: [noKey] };
  var missing = startupNode();
  state.config = { providers: [ok] };
  var guide = startupNode();
  return { diag: diag, targets: targets, boxes: boxes,
    missing: { className: missing.className, title: missing.children[0].text, button: missing.children[2].text, id: missing.children[2].id },
    guide: { className: guide.className, steps: guide.children[1].children.map(function (n) { return n.text; }) } };
})()`, ctx);
console.log(JSON.stringify(r));
"""


@unittest.skipUnless(NODE, "node is not installed")
class TestLogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        output = subprocess.run(
            [NODE, "-e", NODE_SCRIPT] + node_prelude() + [os.path.join(str(WEB_DIR), "startup.js")],
            capture_output=True, text=True, timeout=30, check=True,
        )
        cls.r = json.loads(output.stdout)

    def test_diagnosis(self):
        d = self.r["diag"]
        self.assertEqual(d["none"], "ready")
        self.assertEqual(d["noProviders"], "no_providers")
        self.assertEqual(d["noModels"], "no_models")
        self.assertEqual(d["noKey"]["kind"], "no_key")
        self.assertEqual(d["noKey"]["title"], "The API key of b is missing")
        self.assertEqual(d["ready"], "ready")
        self.assertEqual(d["old"], "ready")
        self.assertEqual(d["chosenNoKey"], "no_key")
        self.assertEqual(d["chosenOk"], "ready")
        self.assertEqual(d["missingDefault"], "ready")
        self.assertEqual(d["skipsEmpty"], "b")

    def test_settings_targets(self):
        new, models, key = self.r["targets"]
        self.assertEqual(new, {"section": "providers", "isNew": True})
        self.assertEqual(models, {"section": "providers", "provider": "c", "key": False})
        self.assertEqual(key, {"section": "providers", "provider": "b", "key": True})

    def test_compose_box(self):
        no_providers, no_key, ready, chat = self.r["boxes"]
        for blocked in (no_providers, no_key):
            self.assertTrue(blocked["disabled"])
            self.assertEqual(blocked["placeholder"], "Set up a provider in Settings to write")
        self.assertIn("Set up a provider", no_providers["notice"])
        self.assertEqual(no_key["notice"], "The API key of b is missing")
        self.assertFalse(ready["disabled"])
        self.assertIn("Type your question or attach files", ready["placeholder"])
        self.assertEqual(ready["notice"], "Ready: you can write now.")
        # A created chat is not blocked.
        self.assertFalse(chat["disabled"])
        self.assertIn("Type what you will tell", chat["placeholder"])

    def test_empty_zone(self):
        missing, guide = self.r["missing"], self.r["guide"]
        self.assertEqual(missing["title"], "The API key of b is missing")
        self.assertEqual(missing["button"], "Add API key")
        self.assertEqual(missing["id"], "btn-startup")
        self.assertEqual(len(guide["steps"]), 3)
        self.assertIn("Review", guide["steps"][1])
        self.assertIn("Send", guide["steps"][2])


class TestWiring(unittest.TestCase):
    def test_key_prompt_opens_card_folded(self):
        # Folded fields keep the key section visible (settings_providers.js).
        self.assertIn("openProviderCard(card, target.provider, true)", read_web("startup.js"))

    def test_file_served_and_loaded(self):
        self.assertIn("startup.js", STATIC_FILES)
        self.assertIn('src="/static/startup.js"', read_web("index.html"))

    def test_accessible_notice(self):
        html = read_web("index.html")
        self.assertRegex(html, r'<p id="startup-announce"[^>]*role="status"[^>]*aria-live="polite"')

    def test_settings_accepts_target(self):
        js = read_web("settings.js")
        self.assertIn("async function openSettings(target)", js)
        self.assertIn("goToSettingsTarget(target)", function_body(js, "openSettings"))

    def test_queries_again_on_close_and_on_key_save(self):
        self.assertIn('"close"', function_body(read_web("startup.js"), "initStartup"))
        self.assertIn("refreshStartup", function_body(read_web("settings_providers.js"), "saveKey"))
        self.assertIn("initStartup()", read_web("app.js"))

    def test_draft_uses_the_empty_zone_and_blocks_buttons(self):
        self.assertIn("startupNode()", function_body(read_web("timeline.js"), "renderTimeline"))
        buttons = function_body(read_web("chats.js"), "updateButtons")
        self.assertIn("startupBlocked()", buttons)
        self.assertIn("applyStartupBox()", buttons)

    def test_reads_key_configured_from_the_config(self):
        js = read_web("startup.js")
        self.assertIn("p.key_configured === false", js)
        self.assertIn("config.default_model", js)


class TestServer(BaseSettings):
    def page_config(self):
        return self.call("GET", "/api/config")

    def test_without_providers(self):
        self.assertEqual(self.page_config()["providers"], [])

    def test_key_configured_without_exposing_the_key(self):
        self.save(settings_payload(provider_payload("fake"), provider_payload("other")))
        with mock.patch.dict(os.environ, {}, clear=False):
            for name in ("FAKE", "OTHER"):
                os.environ.pop("CODEVEIL_API_KEY_" + name, None)
            data = {p["name"]: p for p in self.page_config()["providers"]}
            self.assertIs(data["fake"]["key_configured"], False)
            self.assertIs(data["other"]["key_configured"], False)
            self.call("POST", "/api/settings/key", {"provider": "fake", "key": KEY})
            data = {p["name"]: p for p in self.page_config()["providers"]}
            self.assertIs(data["fake"]["key_configured"], True)
            self.assertIs(data["other"]["key_configured"], False)
            # Only a boolean: no part of the key comes out.
            for fragment in (KEY, KEY[-4:], KEY[:8]):
                self.assertNotIn(fragment, self.responses_text)
            self.call("DELETE", "/api/settings/key/fake")
            self.assertIs(self.page_config()["providers"][0]["key_configured"], False)

    def test_key_from_environment_variable(self):
        self.save(settings_payload(provider_payload("fake")))
        with mock.patch.dict(os.environ, {"CODEVEIL_API_KEY_FAKE": KEY}):
            self.assertIs(self.page_config()["providers"][0]["key_configured"], True)
            self.assertNotIn(KEY, self.responses_text)


if __name__ == "__main__":
    unittest.main()
