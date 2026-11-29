"""Settings without a global "Save": collapsed cards with a summary and
inline Save/Cancel, autosave of loose fields and a save queue.

Structure (index.html, settings*.js and style.css, static) and pure
functions of settings.js and settings_providers.js run with node (skipped
without node). The bodies the page builds go through the server's
settings.validate to check that it accepts them.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import unittest
from html.parser import HTMLParser

from codeveil.configuration import settings
from codeveil.web.server import WEB_DIR

from i18n_dicts import node_prelude

NODE = shutil.which("node")
SETTINGS_FILES = ("settings.js", "settings_providers.js", "settings_nav.js")
AUTOSAVE = {
    "st-default": "network", "st-timeout": "network", "st-archive": "chats",
    "st-delete": "chats", "st-autotitle": "chats", "st-terms": "privacy", "st-user": "privacy",
}


def read_web(name: str) -> str:
    with open(os.path.join(str(WEB_DIR), name), "r", encoding="utf-8") as handle:
        return handle.read()


def function_body(js: str, name: str) -> str:
    """Text of a top-level function (up to its closing brace)."""
    start = re.search(r"^(async )?function %s\(" % name, js, re.M).start()
    end = re.search(r"^\}", js[start:], re.M).end()
    return js[start:start + end]


class Elements(HTMLParser):
    """(tag, attributes, section) of each tag inside dialog-settings."""

    def __init__(self):
        super().__init__()
        self.inside = False
        self.section = None
        self.items = []

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag == "dialog":
            self.inside = data.get("id") == "dialog-settings"
        if not self.inside:
            return
        if data.get("role") == "tabpanel":
            self.section = data["id"][len("st-panel-"):]
        self.items.append((tag, data, self.section))

    def handle_endtag(self, tag):
        if tag == "dialog":
            self.inside = False


class TestStructure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        parser = Elements()
        parser.feed(read_web("index.html"))
        cls.by_id = {d["id"]: (t, d, s) for t, d, s in parser.items if "id" in d}
        cls.html = read_web("index.html")

    def test_no_global_save_or_change_indicator(self):
        for id_ in ("btn-st-save", "st-unsaved", "btn-st-cancel"):
            self.assertNotIn(id_, self.by_id)
        self.assertNotIn("settings.save\"", self.html)
        for name in SETTINGS_FILES:
            js = read_web(name)
            self.assertNotIn("btn-st-save", js, name)
            self.assertNotIn("st-unsaved", js, name)
        # The footer keeps a single "Close".
        tag, data, _ = self.by_id["btn-st-close-foot"]
        self.assertEqual((tag, data.get("type")), ("button", "button"))
        self.assertEqual(data.get("data-i18n"), "common.close")

    def test_each_loose_field_has_its_indicator(self):
        for id_, section in AUTOSAVE.items():
            _, field, where = self.by_id[id_]
            self.assertEqual(where, section, id_)
            _, indicator, where_ind = self.by_id[id_ + "-status"]
            self.assertEqual(where_ind, section, id_)
            self.assertEqual(indicator.get("role"), "status")
            self.assertIn("st-indicator", indicator.get("class", ""))
            self.assertIn(id_ + "-status", field.get("aria-describedby", "").split())
        js = read_web("settings.js")
        for id_ in AUTOSAVE:
            self.assertIn('id: "%s"' % id_, js)

    def test_loose_fields_and_body_use_the_server_names(self):
        js = read_web("settings.js")
        body = function_body(js, "bodyFromConfirmed")
        for key in settings.EDITABLE + ("terms", "user"):
            self.assertIn("%s:" % key, body, key)
        for key in ("default_model", "timeout", "chat_archive_after_days",
                    "chat_delete_after_archived_days", "terms", "user"):
            self.assertIn('key: "%s"' % key, js)
        self.assertIn("data.settings", function_body(js, "runSave"))
        self.assertIn("orphan_keys", js)

    def test_cards_with_summary_and_inline_save_cancel(self):
        js = read_web("settings_providers.js")
        summary = function_body(js, "providerCard")
        for text in ("providerDetails", 't("common.edit")', 't("common.remove")'):
            self.assertIn(text, summary)
        buttons = function_body(js, "editButtons")
        self.assertIn('t("common.save")', buttons)
        self.assertIn('t("common.cancel")', buttons)
        # Adding or editing a model opens the row ONLY with Save/Cancel:
        # no "Remove" in the new row.
        row = function_body(js, "openModelRow")
        self.assertIn("editButtons", row)
        self.assertNotIn("common.remove", row)
        self.assertNotIn("common.remove", function_body(js, "modelFields"))
        # Removing asks for an inline confirmation (no window.confirm).
        self.assertIn("askConfirmation", function_body(js, "confirmRemoveProvider"))
        self.assertIn("askConfirmation", function_body(js, "confirmRemoveModel"))

    def test_saved_provider_folds_its_fields_but_not_on_errors(self):
        js = read_web("settings_providers.js")
        saved = function_body(js, "onProviderSaved")
        self.assertIn("openProviderCard(card, name, true)", saved)
        # The error path of the save returns before reaching onProviderSaved.
        save = function_body(js, "saveProviderCard")
        self.assertLess(save.index("catch (error)"), save.index("onProviderSaved("))
        self.assertIn("return;", save[save.index("catch (error)"):save.index("onProviderSaved(")])
        opened = function_body(js, "openProviderCard")
        self.assertIn("form.hidden = true", opened)
        self.assertIn("foldedProviderHead", opened)
        folded = function_body(js, "foldedProviderHead")
        self.assertIn("form.hidden = false", folded)
        self.assertIn('t("common.edit")', folded)

    def test_provider_card_is_a_label_value_list_with_key_badge(self):
        js = read_web("settings_providers.js")
        details = function_body(js, "providerDetails")
        for text in ('"dl"', '"dt"', '"dd"', "st-badge"):
            self.assertIn(text, details)
        css = read_web("style.css")
        for text in (".st-details", ".st-badge-not_configured", ".st-badge-file", ".st-badge-env",
                     "overflow-wrap: anywhere", "min-width: 0"):
            self.assertIn(text, css)

    def test_key_and_test_use_the_settings_routes(self):
        js = read_web("settings_providers.js")
        self.assertIn('"/api/settings/key"', js)
        self.assertIn('"/api/settings/key/" + encodeURIComponent(name)', js)
        self.assertIn('"/api/settings/test"', js)
        self.assertIn("errorMessage(data.error)", function_body(js, "testSection"))
        for status in ('"file"', '"env"', '"not_configured"'):
            self.assertIn(status, function_body(js, "keySection"))

    def test_saves_go_through_the_queue(self):
        js = read_web("settings.js") + read_web("settings_providers.js")
        # A single POST /api/settings, inside the queue.
        self.assertEqual(js.count('"/api/settings",'), 1)
        self.assertIn('api("POST", "/api/settings", plan.body)',
                      function_body(read_web("settings.js"), "runSave"))
        self.assertIn("refreshStartup", function_body(read_web("settings.js"), "runSave"))

    def test_no_inner_html_or_confirm(self):
        for name in SETTINGS_FILES:
            js = read_web(name)
            for forbidden in ("innerHTML", "window.confirm", "confirm("):
                self.assertNotIn(forbidden, js, name)

    def test_animations_only_with_motion(self):
        css = read_web("style.css")
        cut = css.index("@media (prefers-reduced-motion: no-preference)")
        for selector in (".st-provider.st-enter", ".st-model.st-enter", ".st-confirm.st-enter"):
            self.assertNotIn(selector, css[:cut])
            self.assertIn(selector, css[cut:])
        self.assertNotIn("transition", self.css_block(css[:cut], ".st-indicator {"))
        self.assertIn("transition", self.css_block(css[cut:], ".st-indicator {"))

    @staticmethod
    def css_block(css, selector):
        start = css.index(selector)
        return css[start:css.index("}", start)]

    def test_functions_under_60_lines(self):
        for name in SETTINGS_FILES:
            lines = read_web(name).splitlines()
            start = None
            for i, line in enumerate(lines):
                if re.match(r"^(async )?function \w+", line):
                    start = i
                elif line == "}" and start is not None:
                    self.assertLess(i - start + 1, 60, "%s:%d" % (name, start + 1))
                    start = None


CONFIRMED = {
    "providers": [
        {"name": "acme", "type": "openai", "baseURL": "https://api.acme.example/v1",
         "models": [
             {"id": "acme_dgx/GLM-5.3-Flash", "name": "GLM-5.3-Flash",
              "reasoning_display": "live", "reasoning_effort": "high"},
             {"id": "gpt-x", "name": "gpt-x", "reasoning_display": "final",
              "reasoning_effort": "default"},
         ],
         "max_tokens": None, "timeout": 60, "key": {"status": "file", "variable": "X"}},
        {"name": "local", "type": "anthropic", "baseURL": "http://127.0.0.1:9000",
         "models": [{"id": "one", "name": "one"}],
         "max_tokens": 2000, "timeout": None, "key": {"status": "not_configured", "variable": "Y"}},
    ],
    "default_model": {"provider": "acme", "model": "gpt-x"},
    "timeout": 120, "chat_archive_after_days": 7, "chat_delete_after_archived_days": 30,
    "terms": ["Acme"], "user": [], "orphan_keys": [],
}

NODE_SCRIPT = r"""
const fs = require("fs");
const vm = require("vm");
const ctx = {};
vm.createContext(ctx);
for (const path of process.argv.slice(2)) {
  vm.runInContext(fs.readFileSync(path, "utf8"), ctx);
}
ctx.C = JSON.parse(process.argv[1]);
const r = vm.runInContext(`(function () {
  var copy = JSON.stringify(C);
  var added = {name: "other", type: "openai", baseURL: "https://x.test/v1", max_tokens: "",
    timeout: "", models: [{id: "m1", name: "", reasoning_display: "hidden", reasoning_effort: "low"}]};
  var acmeData = {name: "acme2", type: "openai", baseURL: "https://api.acme.example/v1",
    max_tokens: "100", timeout: "60"};
  var changes = {
    base: bodyFromConfirmed(C),
    added: applySettingsChange(C, {type: "provider", original: null, data: added}),
    rename: applySettingsChange(C, {type: "provider", original: "acme", data: acmeData}),
    removeProvider: applySettingsChange(C, {type: "remove-provider", name: "acme"}),
    removeOther: applySettingsChange(C, {type: "remove-provider", name: "local"}),
    removeModel: applySettingsChange(C, {type: "remove-model", provider: "acme", id: "gpt-x"}),
    removeOnly: applySettingsChange(C, {type: "remove-model", provider: "local", id: "one"}),
    editModel: applySettingsChange(C, {type: "model", provider: "acme", original: "gpt-x",
      model: {id: "gpt-y", name: "", reasoning_display: "live", reasoning_effort: "medium"}}),
    addModel: applySettingsChange(C, {type: "model", provider: "local", original: null,
      model: {id: "two", name: "Two"}}),
    field: applySettingsChange(C, {type: "field", field: "timeout", value: 30}),
    ghost: applySettingsChange(C, {type: "remove-provider", name: "nobody"}),
    unknown: applySettingsChange(C, {type: "other"})
  };
  var num = {kind: "number", min: 1, max: 3650, integer: true};
  var real = {kind: "number", min: 1, max: 3600, integer: false};
  return JSON.stringify({
    untouched: JSON.stringify(C) === copy,
    changes: changes,
    summaries: C.providers.map(providerRows)
      .concat([providerRows({name: "n", type: "openai", baseURL: "", models: [{}]})]),
    models: C.providers[0].models.map(modelSummary),
    hosts: ["https://API.x.com:8443/v1", "http://127.0.0.1:9000", "http://[::1]:80/v1", "no scheme", ""]
      .map(urlHost),
    values: [
      readFieldValue(num, "15"), readFieldValue(num, ""), readFieldValue(num, "0"),
      readFieldValue(num, "4000"), readFieldValue(num, "2.5"), readFieldValue(num, "abc"),
      readFieldValue(real, "2.5"), readFieldValue({kind: "lines"}, " a \\n\\n b \\n"),
      readFieldValue({kind: "default"}, ""), readFieldValue({kind: "default"}, "p\\u0000m/1")
    ],
    confirmed: [
      confirmedFieldValue(C, {key: "timeout", kind: "number"}),
      confirmedFieldValue(C, {key: "terms", kind: "lines"}),
      confirmedFieldValue(C, {key: "default_model", kind: "default"}),
      confirmedFieldValue({}, {key: "chat_archive_after_days", kind: "number"})
    ],
    validateProvider: [
      validateProviderLocal(added, ["acme"], true),
      validateProviderLocal(Object.assign({}, added, {name: "bad name"}), [], true),
      validateProviderLocal(Object.assign({}, added, {name: "acme"}), ["acme"], true),
      validateProviderLocal(Object.assign({}, added, {baseURL: ""}), [], true),
      validateProviderLocal(Object.assign({}, added, {models: [{id: ""}]}), [], true),
      validateProviderLocal(Object.assign({}, added, {models: []}), [], false)
    ],
    validateModel: [
      validateModelLocal({id: "a"}, ["b"]), validateModelLocal({id: ""}, []),
      validateModelLocal({id: "b"}, ["b"])
    ],
    fields: [
      {code: "invalid_provider_name", params: {provider: "provider 1"}},
      {code: "invalid_provider_type", params: {provider: "provider x"}},
      {code: "setting_empty", params: {field: "provider x, baseURL"}},
      {code: "setting_empty", params: {field: "provider type, baseURL"}},
      {code: "base_url_requires_https", params: {provider: "provider x"}},
      {code: "duplicate_model_id", params: {provider: "provider x"}},
      {code: "setting_empty", params: {field: "provider x, model id"}},
      {code: "setting_invalid_text", params: {field: "provider x, display name"}},
      {code: "setting_out_of_range", params: {field: "provider x, max_tokens", min: 1, max: 1000000}},
      {code: "setting_not_number", params: {field: "provider x, timeout"}},
      {code: "duplicate_provider_name"},
      {code: "internal_error"},
      null
    ].map(providerErrorField),
    placeholders: ["file", "env", "not_configured", undefined].map(keyPlaceholder)
  });
})()`, ctx);
process.stdout.write(r);
"""


@unittest.skipUnless(NODE, "node is not installed")
class TestPureFunctions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paths = node_prelude() + [os.path.join(str(WEB_DIR), n) for n in ("core.js",) + SETTINGS_FILES]
        output = subprocess.run(
            [NODE, "-e", NODE_SCRIPT, json.dumps(CONFIRMED)] + paths,
            capture_output=True, text=True, timeout=30, check=True,
        )
        cls.r = json.loads(output.stdout)
        cls.c = cls.r["changes"]

    def test_does_not_modify_the_confirmed_state(self):
        self.assertTrue(self.r["untouched"])

    def test_provider_summary_rows(self):
        def rows(url, models, key, status=None):
            row_key = {"id": "key", "label": "API key", "values": [key]}
            if status:
                row_key["status"] = status
            return [
                {"id": "type", "label": "Type", "values": [rows.type]},
                {"id": "url", "label": "Base URL", "values": [url]},
                {"id": "models", "label": "Models", "values": models},
                row_key,
            ]
        rows.type = "openai"
        first = rows("https://api.acme.example/v1", ["GLM-5.3-Flash", "gpt-x"],
                     "key configured", "file")
        rows.type = "anthropic"
        second = rows("http://127.0.0.1:9000", ["one"], "no key", "not_configured")
        rows.type = "openai"
        third = rows("", [""], "no key", "not_configured")
        self.assertEqual(self.r["summaries"], [first, second, third])

    def test_model_summary(self):
        self.assertEqual(self.r["models"], [
            ["GLM-5.3-Flash", "acme_dgx/GLM-5.3-Flash", "live reasoning",
             "requests high reasoning"],
            ["gpt-x"],
        ])

    def test_saved_key_is_shown_with_fixed_asterisks(self):
        file_, env, no_key, nothing = self.r["placeholders"]
        self.assertTrue(file_.startswith("********"))
        self.assertTrue(env.startswith("********"))
        self.assertEqual(no_key, "")
        self.assertEqual(nothing, "")

    def test_url_host(self):
        self.assertEqual(self.r["hosts"],
                         ["api.x.com", "127.0.0.1", "[::1]", "no scheme", ""])

    def test_base_body_without_keys_and_accepted_by_the_server(self):
        base = self.c["base"]
        self.assertNotIn("key", json.dumps(base["providers"]))
        self.assertNotIn("orphan_keys", base)
        self.assertEqual(base["providers"][0]["max_tokens"], "")
        clean = settings.validate(base)
        self.assertEqual(clean["default_model"], {"provider": "acme", "model": "gpt-x"})
        self.assertEqual(clean["timeout"], 120)
        self.assertEqual(clean["terms"], ["Acme"])

    def test_each_change_starts_from_the_confirmed_one_and_the_server_accepts_it(self):
        for name in ("added", "rename", "removeProvider", "removeOther", "removeModel",
                     "editModel", "addModel", "field"):
            self.assertIn("body", self.c[name], name)
            settings.validate(self.c[name]["body"])
        added = self.c["added"]["body"]["providers"]
        self.assertEqual([p["name"] for p in added], ["acme", "local", "other"])
        self.assertEqual(self.c["field"]["body"]["timeout"], 30)
        self.assertEqual(self.c["field"]["body"]["providers"], self.c["base"]["providers"])
        models = self.c["addModel"]["body"]["providers"][1]["models"]
        self.assertEqual([m["id"] for m in models], ["one", "two"])

    def test_rename_keeps_models_and_follows_the_default(self):
        body = self.c["rename"]["body"]
        self.assertEqual(body["providers"][0]["name"], "acme2")
        self.assertEqual(len(body["providers"][0]["models"]), 2)
        self.assertEqual(body["providers"][0]["max_tokens"], "100")
        self.assertEqual(body["default_model"], {"provider": "acme2", "model": "gpt-x"})
        self.assertEqual(self.c["rename"]["notice"], "")
        edited = self.c["editModel"]["body"]
        self.assertEqual(edited["default_model"], {"provider": "acme", "model": "gpt-y"})
        self.assertEqual(edited["providers"][0]["models"][1],
                         {"id": "gpt-y", "name": "gpt-y", "reasoning_display": "live",
                          "reasoning_effort": "medium"})
        # A model without the fields travels with the default values.
        added = self.c["addModel"]["body"]["providers"][1]["models"][1]
        self.assertEqual(added, {"id": "two", "name": "Two", "reasoning_display": "final",
                                 "reasoning_effort": "default"})
        clean = settings.validate(edited)
        self.assertEqual(clean["providers"][0]["models"][1],
                         {"id": "gpt-y", "name": "gpt-y", "reasoning_display": "live",
                          "reasoning_effort": "medium"})

    def test_removing_the_default_leaves_it_empty_with_a_notice(self):
        for name in ("removeProvider", "removeModel"):
            self.assertIsNone(self.c[name]["body"]["default_model"], name)
            self.assertIn("default model (acme / gpt-x)", self.c[name]["notice"])
        self.assertEqual(self.c["removeOther"]["notice"], "")
        self.assertIsNotNone(self.c["removeOther"]["body"]["default_model"])

    def test_removing_the_only_model_gives_a_clear_message(self):
        self.assertNotIn("body", self.c["removeOnly"])
        self.assertIn("at least one", self.c["removeOnly"]["error"])
        self.assertIn("error", self.c["ghost"])
        self.assertIn("error", self.c["unknown"])

    def test_loose_field_values(self):
        v = self.r["values"]
        self.assertEqual(v[0], {"value": 15})
        for i in (1, 2, 3, 4, 5):
            self.assertIn("error", v[i], i)
        self.assertIn("whole", v[4]["error"])
        self.assertIn("1 to 3650", v[3]["error"])
        self.assertEqual(v[6], {"value": 2.5})
        self.assertEqual(v[7], {"value": ["a", "b"]})
        self.assertEqual(v[8], {"value": None})
        self.assertEqual(v[9], {"value": {"provider": "p", "model": "m/1"}})
        self.assertEqual(self.r["confirmed"], [
            120, ["Acme"], {"provider": "acme", "model": "gpt-x"}, None])

    def test_local_validation(self):
        p = self.r["validateProvider"]
        self.assertIsNone(p[0])
        self.assertEqual([x["field"] for x in p[1:5]],
                         ["st-name", "st-name", "st-url", "st-model-id"])
        self.assertIsNone(p[5])  # a saved one does not require a first model
        m = self.r["validateModel"]
        self.assertIsNone(m[0])
        self.assertEqual(m[1]["field"], "st-model-id")
        self.assertIn("already", m[2]["message"])

    def test_server_error_focuses_its_field(self):
        self.assertEqual(self.r["fields"], [
            "st-name", "st-type", "st-url", "st-url", "st-url", "st-model-id",
            "st-model-id", "st-model-name", "st-max-tokens", "st-provider-timeout",
            "st-name", None, None,
        ])


if __name__ == "__main__":
    unittest.main()
