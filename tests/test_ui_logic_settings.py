"""Tests of codeveil.ui_logic.settings (ports of web/settings.js,
settings_providers.js and settings_nav.js)."""

import copy
import unittest

from codeveil.configuration import settings as service_settings
from codeveil.ui_logic import settings as st
from codeveil.ui_logic.messages import msg


def confirmed():
    return {
        "providers": [
            {"name": "a", "type": "openai", "baseURL": "https://a.example/v1",
             "models": [{"id": "m1", "name": "M1"}, {"id": "m2", "reasoning_effort": "high"}],
             "max_tokens": 100, "key": {"status": "saved", "storage": "keyring"}},
            {"name": "b", "type": "anthropic", "baseURL": "https://b.example",
             "models": [{"id": "x1"}]},
        ],
        "default_model": {"provider": "a", "model": "m1"},
        "timeout": 60, "chat_archive_after_days": 7, "auto_title": False,
        "terms": ["t1"], "user": [],
    }


class BodyTests(unittest.TestCase):
    def test_body_from_confirmed(self):  # bodyFromConfirmed
        body = st.body_from_confirmed(confirmed())
        self.assertEqual(body["providers"][0]["models"][1], {
            "id": "m2", "name": "m2", "reasoning_display": "final", "reasoning_effort": "high"})
        self.assertEqual(body["providers"][1]["max_tokens"], "")
        self.assertEqual(body["default_model"], {"provider": "a", "model": "m1"})
        self.assertEqual(body["chat_delete_after_archived_days"], "")
        self.assertIs(body["auto_title"], False)
        self.assertNotIn("key", body["providers"][0])

    def test_streaming_switch_travels_in_the_body(self):
        data = confirmed()
        data["providers"][1]["stream"] = False
        body = st.body_from_confirmed(data)
        self.assertEqual([p["stream"] for p in body["providers"]], [True, False])
        plan = st.apply_settings_change(data, {
            "type": "provider", "original": "a",
            "data": {"name": "a", "type": "openai", "baseURL": "https://a.example/v1",
                     "max_tokens": "", "timeout": "", "stream": False}})
        self.assertIs(plan.body["providers"][0]["stream"], False)
        clean = service_settings.validate(plan.body)
        self.assertIs(clean["providers"][0]["stream"], False)
        self.assertIs(clean["providers"][1]["stream"], False)

    def test_body_defaults(self):
        body = st.body_from_confirmed({})
        self.assertEqual((body["providers"], body["default_model"], body["auto_title"]), ([], None, True))
        self.assertIsNone(st.body_from_confirmed({"default_model": {"provider": ""}})["default_model"])

    def test_does_not_modify_confirmed(self):
        original = confirmed()
        snapshot = copy.deepcopy(original)
        st.apply_settings_change(original, {"type": "remove-model", "provider": "a", "id": "m2"})
        st.apply_settings_change(original, {"type": "field", "field": "terms", "value": ["z"]})
        self.assertEqual(original, snapshot)


class ChangeTests(unittest.TestCase):
    def apply(self, change, state=None):
        return st.apply_settings_change(state or confirmed(), change)

    def test_unknown_change(self):
        self.assertEqual(self.apply({"type": "nope"}).error, msg("settings.unknownChange"))
        self.assertEqual(self.apply(None).error, msg("settings.unknownChange"))

    def test_add_provider(self):  # APPLY_CHANGE.provider
        data = {"name": "c", "type": "openai", "baseURL": "https://c", "models": [{"id": "n1"}]}
        plan = self.apply({"type": "provider", "original": None, "data": data})
        self.assertEqual([p["name"] for p in plan.body["providers"]], ["a", "b", "c"])
        self.assertEqual(plan.body["providers"][2]["models"], [{"id": "n1"}])

    def test_edit_provider_keeps_models_and_follows_rename_in_default(self):
        data = {"name": "z", "type": "openai", "baseURL": "https://z", "max_tokens": "", "timeout": ""}
        plan = self.apply({"type": "provider", "original": "a", "data": data})
        self.assertEqual(plan.body["providers"][0]["name"], "z")
        self.assertEqual(len(plan.body["providers"][0]["models"]), 2)
        self.assertEqual(plan.body["default_model"], {"provider": "z", "model": "m1"})
        self.assertIsNone(plan.notice)

    def test_edit_missing_provider(self):
        plan = self.apply({"type": "provider", "original": "gone", "data": {"name": "q"}})
        self.assertEqual(plan.error, msg("settings.providerGone"))

    def test_remove_provider_and_default_falls_back(self):  # checkDefault
        plan = self.apply({"type": "remove-provider", "name": "a"})
        self.assertEqual([p["name"] for p in plan.body["providers"]], ["b"])
        self.assertIsNone(plan.body["default_model"])
        self.assertEqual(plan.notice, msg("settings.defaultGone", provider="a", model="m1"))
        self.assertEqual(self.apply({"type": "remove-provider", "name": "q"}).error,
                         msg("settings.providerGone"))

    def test_remove_default_model_falls_back_to_first(self):
        plan = self.apply({"type": "remove-model", "provider": "a", "id": "m1"})
        self.assertIsNone(plan.body["default_model"])  # None = the first one of the list
        self.assertEqual(plan.notice.key, "settings.defaultGone")
        self.assertEqual([m["id"] for m in plan.body["providers"][0]["models"]], ["m2"])

    def test_remove_other_model_keeps_default(self):
        plan = self.apply({"type": "remove-model", "provider": "a", "id": "m2"})
        self.assertEqual(plan.body["default_model"], {"provider": "a", "model": "m1"})
        self.assertIsNone(plan.notice)

    def test_remove_only_model(self):  # settings.onlyModel
        plan = self.apply({"type": "remove-model", "provider": "b", "id": "x1"})
        self.assertEqual(plan.error, msg("settings.onlyModel"))
        self.assertEqual(self.apply({"type": "remove-model", "provider": "b", "id": "q"}).error,
                         msg("settings.modelGone"))
        self.assertEqual(self.apply({"type": "remove-model", "provider": "q", "id": "x"}).error,
                         msg("settings.providerGone"))

    def test_add_and_edit_model(self):
        plan = self.apply({"type": "model", "provider": "b", "original": None,
                           "model": {"id": "x2", "name": "", "reasoning_display": "live"}})
        self.assertEqual(plan.body["providers"][1]["models"][1],
                         {"id": "x2", "name": "x2", "reasoning_display": "live", "reasoning_effort": "default"})
        plan = self.apply({"type": "model", "provider": "a", "original": "m1", "model": {"id": "m1b"}})
        self.assertEqual(plan.body["default_model"], {"provider": "a", "model": "m1b"})
        self.assertEqual(self.apply({"type": "model", "provider": "a", "original": "q",
                                     "model": {"id": "z"}}).error, msg("settings.modelGone"))
        self.assertEqual(self.apply({"type": "model", "provider": "q", "model": {"id": "z"}}).error,
                         msg("settings.providerGone"))

    def test_field_change(self):
        plan = self.apply({"type": "field", "field": "terms", "value": ["a", "b"]})
        self.assertEqual(plan.body["terms"], ["a", "b"])


class QueueTests(unittest.TestCase):
    def test_each_change_applies_on_last_confirmed_state(self):  # saveSettingsChange
        state = confirmed()
        sent = []

        def send(body):
            sent.append(copy.deepcopy(body))
            new = copy.deepcopy(state)
            new["providers"] = body["providers"]
            new["terms"] = body["terms"]
            return {"settings": new, "keys_cleared": ["b"] if len(sent) == 2 else []}

        queue = st.SaveQueue(state, send)
        queue.save({"type": "field", "field": "terms", "value": ["one"]})
        result = queue.save({"type": "remove-model", "provider": "a", "id": "m2"})
        self.assertEqual(sent[1]["terms"], ["one"])  # the first save was not overwritten
        self.assertEqual(result["notice"], [msg("settings.key.clearedOnChange", names="b")])
        self.assertEqual(len(queue.confirmed["providers"][0]["models"]), 1)

    def test_error_does_not_block_next_save(self):
        queue = st.SaveQueue(confirmed(), lambda body: {"settings": confirmed()})
        with self.assertRaises(st.SaveError) as caught:
            queue.save({"type": "remove-provider", "name": "gone"})
        self.assertEqual(caught.exception.message, msg("settings.providerGone"))
        self.assertEqual(queue.save({"type": "field", "field": "timeout", "value": 5}), {"notice": []})

    def test_send_failure_keeps_confirmed(self):
        def send(body):
            raise RuntimeError("server")
        queue = st.SaveQueue(confirmed(), send)
        with self.assertRaises(RuntimeError):
            queue.save({"type": "field", "field": "timeout", "value": 5})
        self.assertEqual(queue.confirmed["timeout"], 60)

    def test_notice_from_default_gone(self):
        state = confirmed()
        queue = st.SaveQueue(state, lambda body: {"settings": {**state, "default_model": None}})
        result = queue.save({"type": "remove-provider", "name": "a"})
        self.assertEqual(result["notice"][0].key, "settings.defaultGone")


class FieldTests(unittest.TestCase):
    def definition(self, key):
        return next(d for d in st.LOOSE_FIELDS if d["key"] == key)

    def test_lines(self):  # textLines / readFieldValue
        self.assertEqual(st.read_field_value(self.definition("terms"), " a \n\n b\n"), {"value": ["a", "b"]})
        self.assertEqual(st.read_field_value(self.definition("terms"), None), {"value": []})

    def test_default_model(self):
        d = self.definition("default_model")
        self.assertEqual(st.read_field_value(d, "p\x00m"), {"value": {"provider": "p", "model": "m"}})
        self.assertEqual(st.read_field_value(d, ""), {"value": None})
        self.assertEqual(st.read_field_value(d, "nodelimiter"), {"value": None})

    def test_number_errors(self):
        d = self.definition("chat_archive_after_days")
        limits = {"min": 1, "max": 3650}
        self.assertEqual(st.read_field_value(d, " ")["error"], msg("settings.numberRequired", **limits))
        self.assertEqual(st.read_field_value(d, "abc")["error"], msg("settings.numberInvalid", **limits))
        self.assertEqual(st.read_field_value(d, "-3")["error"], msg("settings.numberInvalid", **limits))
        self.assertEqual(st.read_field_value(d, "1.5")["error"], msg("settings.integerRequired", **limits))
        self.assertEqual(st.read_field_value(d, "0")["error"], msg("settings.outOfRange", **limits))
        self.assertEqual(st.read_field_value(d, "3651")["error"], msg("settings.outOfRange", **limits))
        self.assertEqual(st.read_field_value(d, "30"), {"value": 30})

    def test_float_timeout(self):
        d = self.definition("timeout")
        self.assertEqual(st.read_field_value(d, "2.5"), {"value": 2.5})
        self.assertEqual(st.read_field_value(d, "3600"), {"value": 3600})
        self.assertEqual(st.read_field_value(d, "3600.5")["error"].key, "settings.outOfRange")

    def test_confirmed_values(self):  # confirmedFieldValue
        c = confirmed()
        self.assertEqual(st.confirmed_field_value(c, self.definition("timeout")), 60)
        self.assertIsNone(st.confirmed_field_value(c, self.definition("chat_delete_after_archived_days")))
        self.assertIs(st.confirmed_field_value(c, self.definition("auto_title")), False)
        self.assertIs(st.confirmed_field_value({}, self.definition("auto_title")), True)
        self.assertEqual(st.confirmed_field_value(c, self.definition("terms")), ["t1"])
        self.assertEqual(st.confirmed_field_value(c, self.definition("default_model")),
                         {"provider": "a", "model": "m1"})
        self.assertIsNone(st.confirmed_field_value({}, self.definition("default_model")))
        self.assertFalse(st.field_needs_save(self.definition("timeout"), 60, c))
        self.assertTrue(st.field_needs_save(self.definition("timeout"), 61, c))

    def test_days_note_defaults(self):  # paintDaysNote
        self.assertEqual(st.days_note_params("", " "), {"archive": "7", "delete": "30"})
        self.assertEqual(st.days_note_params("3", "9"), {"archive": "3", "delete": "9"})


class CardTests(unittest.TestCase):
    def test_url_host(self):  # urlHost
        self.assertEqual(st.url_host("HTTPS://Api.Example.com:8080/v1"), "api.example.com")
        self.assertEqual(st.url_host("http://[::1]:11434/v1"), "[::1]")
        self.assertEqual(st.url_host(" localhost "), "localhost")
        self.assertEqual(st.url_host(None), "")

    def test_key_placeholder(self):  # keyPlaceholder
        self.assertEqual(st.key_placeholder_key("saved"), "settings.key.placeholderSaved")
        self.assertIsNone(st.key_placeholder_key("file"))
        self.assertIsNone(st.key_placeholder_key("unreadable"))
        self.assertIsNone(st.key_placeholder_key("not_configured"))

    def test_provider_rows(self):  # providerRows
        rows = st.provider_rows(confirmed()["providers"][0])
        self.assertEqual([r["id"] for r in rows], ["type", "url", "models", "key"])
        self.assertEqual(rows[2]["values"], ["M1", "m2"])
        self.assertEqual(rows[3]["values"], [msg("settings.provider.keyConfigured")])
        self.assertEqual(rows[3]["status"], "saved")
        rows = st.provider_rows({"key": {"status": "weird"}})
        self.assertEqual((rows[0]["values"], rows[3]["status"], rows[3]["values"]),
                         ([msg("settings.provider.typeOpenai")], "not_configured", [msg("settings.provider.noKey")]))
        self.assertEqual(st.provider_rows({"key": {"status": "env"}})[3]["values"],
                         [msg("settings.provider.noKey")])
        for status in ("unreadable", "target_changed"):
            row = st.provider_rows({"key": {"status": status}})[3]
            self.assertEqual((row["status"], row["values"]),
                             (status, [msg("settings.key.status." + status)]))

    def test_key_status_and_storage_values(self):
        for value in ("saved", "not_configured", "unreadable", "target_changed"):
            self.assertEqual(st.key_status_value(value), value)
        for value in ("file", "env", None, ""):
            self.assertEqual(st.key_status_value(value), "not_configured")
        self.assertEqual([st.key_storage_value(v) for v in ("keyring", "file", "x", None)],
                         ["keyring", "file", "", ""])

    def test_model_summary(self):  # modelSummary
        self.assertEqual(st.model_summary({"id": "m"}), ["m"])
        self.assertEqual(st.model_summary({"id": "m", "name": "m"}), ["m"])
        self.assertEqual(st.model_summary({"id": "m", "name": "Nice", "reasoning_display": "live",
                                           "reasoning_effort": "low"}),
                         ["Nice", "m", msg("settings.model.summaryLive"),
                          msg("settings.model.summaryEffort", effort=msg("settings.model.effort.low"))])
        self.assertEqual(st.model_summary({"id": "m", "reasoning_display": "hidden"})[1],
                         msg("settings.model.summaryHidden"))

    def test_validate_provider_local(self):  # validateProviderLocal
        good = {"name": "my-ai_1", "baseURL": "https://x", "models": [{"id": "m"}]}
        self.assertIsNone(st.validate_provider_local(good, ["other"], True))
        for name in ("", "bad name", "a" * 65, "\u00f1"):
            error = st.validate_provider_local(dict(good, name=name), [], False)
            self.assertEqual((error["message"], error["field"]), (msg("settings.provider.invalidName"), "st-name"))
        error = st.validate_provider_local(dict(good, name="OTHER"), ["other"], False)
        self.assertEqual(error["message"], msg("settings.provider.duplicateName"))
        error = st.validate_provider_local(dict(good, baseURL=""), [], False)
        self.assertEqual(error["field"], "st-url")
        error = st.validate_provider_local(dict(good, models=[]), [], True)
        self.assertEqual(error, {"message": msg("settings.provider.firstModelRequired"),
                                 "field": "st-model-id"})
        self.assertIsNone(st.validate_provider_local(dict(good, models=[]), [], False))

    def test_validate_model_local(self):  # validateModelLocal
        self.assertEqual(st.validate_model_local({"id": ""}, [])["message"], msg("settings.model.idRequired"))
        self.assertEqual(st.validate_model_local({"id": "a"}, ["a"])["message"], msg("settings.model.duplicateId"))
        self.assertIsNone(st.validate_model_local({"id": "a"}, ["b"]))

    def test_provider_error_field(self):  # providerErrorField
        self.assertEqual(st.provider_error_field(
            {"code": "x", "params": {"field": "provider a, baseURL"}}), "st-url")
        self.assertEqual(st.provider_error_field(
            {"code": "x", "params": {"field": "provider a, model id"}}), "st-model-id")
        self.assertEqual(st.provider_error_field({"code": "invalid_provider_type", "params": {}}), "st-type")
        self.assertIsNone(st.provider_error_field({"code": "other"}))
        self.assertIsNone(st.provider_error_field(None))
        self.assertIsNone(st.provider_error_field({}))


class NavTests(unittest.TestCase):
    def test_next_section(self):  # nextSection
        self.assertEqual(st.next_section(4, 5, "ArrowRight"), 0)
        self.assertEqual(st.next_section(0, 5, "ArrowUp"), 4)
        self.assertEqual(st.next_section(2, 5, "Home"), 0)
        self.assertEqual(st.next_section(2, 5, "End"), 4)
        self.assertIsNone(st.next_section(2, 5, "a"))

    def test_section_for_error(self):  # sectionForError
        self.assertEqual(st.section_for_error({"code": "c", "params": {"field": "global timeout"}}),
                         {"section": "network", "field": "st-timeout"})
        self.assertEqual(st.section_for_error({"code": "c", "params": {"field": "sensitive terms"}}),
                         {"section": "privacy", "field": "st-terms"})
        self.assertEqual(st.section_for_error({"code": "invalid_default_model"}),
                         {"section": "network", "field": "st-default"})
        self.assertEqual(st.section_for_error({"code": "c", "params": {"provider": "p"}}),
                         {"section": "providers", "field": None})
        self.assertEqual(st.section_for_error({"code": "c", "params": {"field": "provider p, timeout"}}),
                         {"section": "providers", "field": None})
        self.assertEqual(st.section_for_error({"code": "invalid_base_url"}),
                         {"section": "providers", "field": None})
        self.assertIsNone(st.section_for_error({"code": "unknown"}))
        self.assertIsNone(st.section_for_error({}))

    def test_valid_settings_size(self):  # validSettingsSize
        self.assertIsNone(st.valid_settings_size(None, 1000, 800))
        self.assertIsNone(st.valid_settings_size({"width": "1"}, 1000, 800))
        self.assertIsNone(st.valid_settings_size({"width": 600, "height": 500}, 530, 800))
        self.assertEqual(st.valid_settings_size({"width": 100, "height": 5000}, 1000, 800),
                         {"width": 520, "height": 784})
        self.assertEqual(st.valid_settings_size({"width": 700.4, "height": 600.5}, 1000, 800),
                         {"width": 700, "height": 601})


class ServiceAcceptsBodies(unittest.TestCase):
    """The bodies built on the client side pass the service validation
    (codeveil.configuration.settings.validate), with no key in them."""

    def test_base_body(self):
        body = st.body_from_confirmed(confirmed())
        self.assertNotIn("key", str(body["providers"]))
        self.assertNotIn("orphan_keys", body)
        clean = service_settings.validate(body)
        self.assertEqual(clean["default_model"], {"provider": "a", "model": "m1"})
        self.assertEqual(clean["terms"], ["t1"])

    def test_every_change(self):
        changes = (
            {"type": "provider", "original": None,
             "data": {"name": "c", "type": "openai", "baseURL": "https://c.example/v1",
                      "models": [{"id": "n1"}]}},
            {"type": "provider", "original": "a",
             "data": {"name": "z", "type": "openai", "baseURL": "https://z.example/v1",
                      "max_tokens": "", "timeout": ""}},
            {"type": "remove-provider", "name": "a"},
            {"type": "remove-model", "provider": "a", "id": "m1"},
            {"type": "remove-model", "provider": "a", "id": "m2"},
            {"type": "model", "provider": "b", "original": None,
             "model": {"id": "x2", "name": "", "reasoning_display": "live"}},
            {"type": "model", "provider": "a", "original": "m1",
             "model": {"id": "m1b", "reasoning_effort": "medium"}},
            {"type": "field", "field": "timeout", "value": 30},
        )
        for change in changes:
            plan = st.apply_settings_change(confirmed(), change)
            self.assertIsNone(plan.error, change)
            service_settings.validate(plan.body)

