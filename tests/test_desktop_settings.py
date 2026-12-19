"""Settings dialog tests: the bridge against a real service, the providers
model, and the dialog loaded in QML (offscreen). The module skips without
PySide6."""

from __future__ import annotations

import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    import PySide6  # noqa: F401
except ImportError:  # pragma: no cover - depends on the environment
    raise unittest.SkipTest("PySide6 is not installed")

from PySide6.QtCore import (  # noqa: E402
    QCoreApplication,
    QEventLoop,
    QTimer,
    qInstallMessageHandler,
)
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlExpression  # noqa: E402

from service_base import FakeProviderService, ServiceHome  # noqa: E402
from test_api import KEY, FakeProvider  # noqa: E402

from codeveil.desktop.appstate import AppState  # noqa: E402
from codeveil.providers import keystore  # noqa: E402
from codeveil.desktop.bridge.context import AppEvents, BridgeContext  # noqa: E402
from codeveil.desktop.bridge.settings import (  # noqa: E402
    SettingsBridge,
    error_text,
    msg_text,
    text_of,
)
from codeveil.desktop.bridge.tasks import TaskRunner  # noqa: E402
from codeveil.desktop.i18n import Translator  # noqa: E402
from codeveil.desktop.models.providers import ProvidersModel  # noqa: E402
from codeveil.i18n import load_language  # noqa: E402
from codeveil.ui_logic.settings import LOOSE_FIELDS  # noqa: E402

_APP = None


def gui_app():
    """One QGuiApplication for the whole test process."""
    global _APP
    app = QCoreApplication.instance()
    if app is None:
        from PySide6.QtQuickControls2 import QQuickStyle

        QQuickStyle.setStyle("Basic")
        app = QGuiApplication(["codeveil-tests"])
    _APP = app
    return app


def spin_until(predicate, timeout_ms=5000):
    """Runs the event loop until predicate() is true or the time is up."""
    loop = QEventLoop()
    timer = QTimer()
    timer.setInterval(10)
    deadline = QTimer()
    deadline.setSingleShot(True)
    timer.timeout.connect(lambda: loop.quit() if predicate() else None)
    deadline.timeout.connect(loop.quit)
    timer.start()
    deadline.start(timeout_ms)
    loop.exec()
    timer.stop()
    deadline.stop()
    return predicate()


def spin(ms):
    spin_until(lambda: False, ms)


def model(model_id, name="", display="final", effort="default"):
    return {"id": model_id, "name": name, "reasoning_display": display,
            "reasoning_effort": effort}


def provider_data(name="acme", url="https://api.acme.example/v1", kind="openai", first="m1"):
    return {"name": name, "type": kind, "baseURL": url, "max_tokens": "", "timeout": "",
            "models": [model(first)]}


# ---------------------------------------------------------------------------
# Texts
# ---------------------------------------------------------------------------

class TestTexts(unittest.TestCase):

    def setUp(self):
        self.en = load_language("en")
        self.es = load_language("es")

    def test_message_with_params_and_a_nested_message(self):
        message = {"key": "settings.model.summaryEffort",
                   "params": {"effort": {"key": "settings.model.effort.high", "params": {}}}}
        self.assertEqual(msg_text(self.en, message), "requests high reasoning")
        self.assertEqual(msg_text(self.es, message), self.es.t(
            "settings.model.summaryEffort", {"effort": self.es.t("settings.model.effort.high")}))

    def test_known_error_code_is_translated_with_its_params(self):
        error = {"code": "setting_out_of_range", "message": "english",
                 "params": {"field": "global timeout", "min": 1, "max": 3600}}
        self.assertEqual(error_text(self.en, error), "global timeout: out of range (1 to 3600).")
        self.assertNotEqual(error_text(self.es, error), error_text(self.en, error))
        # The field label is translated too (labels.*).
        self.assertEqual(error_text(self.es, error), self.es.t("errors.setting_out_of_range", {
            "field": self.es.t("labels.global_timeout"), "min": 1, "max": 3600}))

    def test_display_messages_with_verbatim_text(self):
        self.assertEqual(text_of(self.es, {"key": "", "params": {}, "verbatim": "raw"}), "raw")
        self.assertEqual(text_of(self.en, {"key": "error.provider", "params": {"status": 500},
                                           "verbatim": "body"}),
                         "Provider error (HTTP 500): body")

    def test_unknown_code_or_missing_param_falls_back_to_the_service_message(self):
        self.assertEqual(error_text(self.en, {"code": "no_such_code", "message": "plain"}), "plain")
        self.assertEqual(
            error_text(self.en, {"code": "setting_empty", "message": "service text", "params": {}}),
            "service text")
        self.assertEqual(error_text(self.en, {"code": "no_such_code"}), "unknown error")

    def test_provider_error_is_verbatim_after_a_translated_label(self):
        body = '{"error": {"message": "invalid key <b>raw</b>"}}'
        for status_in in ({"status": 401}, {"params": {"status": 401}}):
            error = {"code": "provider_error", "message": body, **status_in}
            self.assertEqual(error_text(self.en, error), "Provider error (HTTP 401): " + body)
            self.assertTrue(error_text(self.es, error).endswith(" " + body))
            self.assertNotIn("HTTP 401", error_text(self.es, error)[len(body):])
        no_status = {"code": "provider_error", "status": None, "message": "boom"}
        self.assertEqual(error_text(self.en, no_status), "Provider error: boom")

    def test_text_of_handles_the_three_shapes(self):
        self.assertEqual(text_of(self.en, "plain"), "plain")
        self.assertEqual(text_of(self.en, None), "")
        self.assertEqual(text_of(self.en, {"key": "common.save", "params": {}}), "Save")
        self.assertEqual(text_of(self.en, {"code": "api_key_empty", "message": "x"}), "Empty API key.")


# ---------------------------------------------------------------------------
# Providers model
# ---------------------------------------------------------------------------

def view_provider(name, models=("m1",), key=None, url="https://x.example/v1"):
    return {
        "name": name, "type": "openai", "baseURL": url,
        "models": [{"id": m, "name": m, "reasoning_display": "final",
                    "reasoning_effort": "default"} for m in models],
        "max_tokens": None, "timeout": None,
        "key": key or {"status": "not_configured"},
    }


class TestProvidersModel(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        gui_app()

    def roles(self, model_, row):
        names = {int(role): bytes(name).decode() for role, name in model_.roleNames().items()}
        index = model_.index(row)
        return {name: model_.data(index, role) for role, name in names.items()}

    def test_rows_expose_the_card_data(self):
        providers = ProvidersModel()
        providers.set_providers([view_provider(
            "acme", ("m1", "m2"), {"status": "saved", "storage": "keyring"})])
        row = self.roles(providers, 0)
        self.assertEqual(
            (row["name"], row["type"], row["host"], row["modelCount"], row["keyStatus"],
             row["keyStorage"], row["hasKey"]),
            ("acme", "openai", "x.example", 2, "saved", "keyring", True))
        self.assertEqual([m["id"] for m in row["models"]], ["m1", "m2"])
        self.assertEqual({r["id"] for r in row["rows"]}, {"type", "url", "models", "key"})
        key_row = next(r for r in row["rows"] if r["id"] == "key")
        self.assertEqual(key_row["status"], "saved")
        self.assertEqual(key_row["values"][0]["key"], "settings.provider.keyConfigured")

    def test_model_summary_parts_are_text_or_messages(self):
        item = view_provider("acme")
        item["models"] = [{"id": "m1", "name": "Nice", "reasoning_display": "live",
                           "reasoning_effort": "low"}]
        providers = ProvidersModel()
        providers.set_providers([item])
        summary = self.roles(providers, 0)["models"][0]["summary"]
        self.assertEqual(summary[0], "Nice")
        self.assertEqual(summary[1], "m1")
        self.assertEqual(summary[2]["key"], "settings.model.summaryLive")
        self.assertEqual(summary[3]["key"], "settings.model.summaryEffort")
        self.assertEqual(self.roles(providers, 0)["models"][0]["displayName"], "Nice")

    def test_update_keeps_existing_rows_and_inserts_removes_and_moves(self):
        providers = ProvidersModel()
        events = []
        providers.rowsInserted.connect(lambda *a: events.append("insert"))
        providers.rowsRemoved.connect(lambda *a: events.append("remove"))
        providers.rowsMoved.connect(lambda *a: events.append("move"))
        changed = []
        providers.dataChanged.connect(lambda first, last, *a: changed.append(first.row()))
        providers.set_providers([view_provider("a"), view_provider("b"), view_provider("c")])
        self.assertEqual(providers.names(), ["a", "b", "c"])
        events.clear()
        changed.clear()
        # Same names: nothing is inserted or removed, every row is refreshed.
        providers.set_providers([view_provider("a"), view_provider("b", ("x", "y")), view_provider("c")])
        self.assertEqual(events, [])
        self.assertEqual(changed, [0, 1, 2])
        self.assertEqual(self.roles(providers, 1)["modelCount"], 2)
        # b removed, d added, a and c kept.
        providers.set_providers([view_provider("a"), view_provider("c"), view_provider("d")])
        self.assertEqual(providers.names(), ["a", "c", "d"])
        self.assertEqual(events, ["remove", "insert"])
        # Reordered.
        providers.set_providers([view_provider("d"), view_provider("a"), view_provider("c")])
        self.assertEqual(providers.names(), ["d", "a", "c"])
        self.assertIn("move", events)

    def test_update_key_changes_the_status_and_the_key_row(self):
        providers = ProvidersModel()
        providers.set_providers([view_provider("acme")])
        providers.update_key("acme", {"status": "saved", "storage": "file"})
        row = self.roles(providers, 0)
        self.assertEqual((row["keyStatus"], row["keyStorage"], row["hasKey"]), ("saved", "file", True))
        key_rows = [r for r in row["rows"] if r["id"] == "key"]
        self.assertEqual(len(key_rows), 1)
        self.assertEqual(key_rows[0]["values"][0]["key"], "settings.provider.keyConfigured")
        providers.update_key("acme", {"status": "unreadable", "storage": "keyring"})
        row = self.roles(providers, 0)
        self.assertEqual((row["keyStatus"], row["hasKey"]), ("unreadable", True))
        key_row = next(r for r in row["rows"] if r["id"] == "key")
        self.assertEqual(key_row["values"][0]["key"], "settings.key.status.unreadable")
        providers.update_key("acme", {"status": "weird", "storage": "elsewhere"})
        row = self.roles(providers, 0)
        self.assertEqual((row["keyStatus"], row["keyStorage"]), ("not_configured", ""))
        providers.update_key("acme", {"status": "not_configured", "storage": ""})
        self.assertFalse(self.roles(providers, 0)["hasKey"])


# ---------------------------------------------------------------------------
# Bridge
# ---------------------------------------------------------------------------

class BridgeCase:
    """Mixin: a SettingsBridge on top of self.service."""

    @classmethod
    def setUpClass(cls):
        gui_app()

    def make_bridge(self):
        self.tasks = TaskRunner()
        self.state = AppState(Translator("en"))
        self.events = AppEvents()
        ctx = BridgeContext(self.service, self.tasks, self.state, self.events)
        self.bridge = SettingsBridge(ctx)
        self.results = {}
        self.fields = []
        self.saved_events = 0
        self.bridge.done.connect(lambda tag, result: self.results.__setitem__(tag, dict(result)))
        self.bridge.fieldStatus.connect(
            lambda field, kind, message: self.fields.append((field, kind, dict(message or {}))))
        self.events.settingsChanged.connect(self._count_saved)
        self.addCleanup(self.tasks.wait_for_done, 3000)
        self.bridge.reload()
        self.assertTrue(spin_until(lambda: self.bridge.loaded))
        return self.bridge

    def _count_saved(self):
        self.saved_events += 1

    def run_op(self, tag, call, *args):
        """Starts a bridge operation and returns its done(tag) result."""
        self.results.pop(tag, None)
        call(tag, *args)
        self.assertTrue(spin_until(lambda: tag in self.results), tag)
        return self.results[tag]

    def settle_field(self, field_id, kinds=("ok", "error"), start=0):
        self.assertTrue(spin_until(
            lambda: any(f[0] == field_id and f[1] in kinds for f in self.fields[start:])))
        return [f for f in self.fields[start:] if f[0] == field_id]

    def model_names(self):
        return self.bridge.providers.names()

    def view(self):
        return self.service.settings_view()


class TestBridgeProviders(BridgeCase, ServiceHome):

    def test_loads_the_saved_settings(self):
        bridge = self.make_bridge()
        self.assertEqual(bridge.providerCount, 0)
        self.assertEqual((bridge.archiveDays, bridge.deleteDays), ("7", "30"))
        self.assertTrue(bridge.autoTitle)
        self.assertEqual(bridge.defaultIndex, -1)
        self.assertEqual(bridge.terms, "")
        self.assertEqual([code["code"] for code in bridge.languages][:2], ["en", "es"])
        self.assertEqual(bridge.sections, ["providers", "network", "chats", "appearance", "privacy",
                                           "libraries", "about"])

    def test_opening_the_dialog_reloads_the_settings(self):
        bridge = self.make_bridge()
        self.service.save_settings({"providers": [{"name": "outside", "type": "openai",
                                                   "baseURL": "https://o.example/v1",
                                                   "models": [{"id": "m1"}]}]})
        self.state.openSettings(-1)
        self.assertTrue(spin_until(lambda: bridge.providerCount == 1))
        self.assertEqual(self.model_names(), ["outside"])

    def test_new_provider_is_saved_with_its_first_model(self):
        bridge = self.make_bridge()
        result = self.run_op("t", bridge.saveProvider, "", provider_data())
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["notices"], [])
        self.assertEqual(self.model_names(), ["acme"])
        self.assertEqual(self.saved_events, 1)
        saved = self.view()["providers"][0]
        self.assertEqual((saved["name"], saved["baseURL"], [m["id"] for m in saved["models"]]),
                         ("acme", "https://api.acme.example/v1", ["m1"]))

    def test_local_validation_stops_before_the_service(self):
        bridge = self.make_bridge()
        self.run_op("a", bridge.saveProvider, "", provider_data())
        calls = []
        original = self.service.save_settings
        self.service.save_settings = lambda body: calls.append(body) or original(body)
        cases = [
            (provider_data(name="bad name"), "settings.provider.invalidName", "st-name"),
            (provider_data(name="ACME"), "settings.provider.duplicateName", "st-name"),
            (provider_data(name="other", url=""), "settings.provider.urlRequired", "st-url"),
            (dict(provider_data(name="other"), models=[model("")]),
             "settings.provider.firstModelRequired", "st-model-id"),
        ]
        for index, (data, key, field) in enumerate(cases):
            result = self.run_op("v%d" % index, bridge.saveProvider, "", data)
            self.assertFalse(result["ok"])
            self.assertEqual((result["message"]["key"], result["field"]), (key, field))
        self.assertEqual(calls, [])
        self.assertEqual(self.saved_events, 1)

    def test_service_error_points_to_the_field(self):
        bridge = self.make_bridge()
        result = self.run_op("t", bridge.saveProvider, "",
                             provider_data(url="http://remote.example/v1"))
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "base_url_requires_https")
        self.assertEqual(result["field"], "st-url")
        self.assertEqual(result["target"], {"tab": 0, "field": ""})
        self.assertEqual(bridge.text(result["message"]),
                         load_language("en").t("errors.base_url_requires_https"))
        self.assertEqual(self.saved_events, 0)
        self.assertEqual(self.model_names(), [])

    def test_editing_a_provider_keeps_its_models_and_renames_the_default(self):
        bridge = self.make_bridge()
        self.run_op("a", bridge.saveProvider, "", provider_data())
        self.run_op("m", bridge.saveModel, "acme", "", model("m2"))
        bridge.autosaveDefault("acme", "m2")
        self.settle_field("st-default")
        data = {"name": "acme2", "type": "openai", "baseURL": "https://new.example/v1",
                "max_tokens": "512", "timeout": "30"}
        result = self.run_op("e", bridge.saveProvider, "acme", data)
        self.assertTrue(result["ok"], result)
        view = self.view()
        self.assertEqual([p["name"] for p in view["providers"]], ["acme2"])
        self.assertEqual([m["id"] for m in view["providers"][0]["models"]], ["m1", "m2"])
        self.assertEqual((view["providers"][0]["max_tokens"], view["providers"][0]["timeout"]), (512, 30))
        self.assertEqual(view["default_model"], {"provider": "acme2", "model": "m2"})
        self.assertEqual(self.model_names(), ["acme2"])

    def test_model_add_edit_remove_and_its_local_errors(self):
        bridge = self.make_bridge()
        self.run_op("a", bridge.saveProvider, "", provider_data())
        added = self.run_op("m", bridge.saveModel, "acme", "", model("m2", "Two", "live", "high"))
        self.assertTrue(added["ok"], added)
        duplicate = self.run_op("d", bridge.saveModel, "acme", "", model("m2"))
        self.assertEqual((duplicate["message"]["key"], duplicate["field"]),
                         ("settings.model.duplicateId", "st-model-id"))
        missing = self.run_op("i", bridge.saveModel, "acme", "m2", model(""))
        self.assertEqual(missing["message"]["key"], "settings.model.idRequired")
        # Renaming a model onto its own id is not a duplicate.
        renamed = self.run_op("r", bridge.saveModel, "acme", "m2", model("m2", "Second"))
        self.assertTrue(renamed["ok"], renamed)
        models = self.view()["providers"][0]["models"]
        self.assertEqual(models[1], {"id": "m2", "name": "Second", "reasoning_display": "final",
                                     "reasoning_effort": "default"})
        removed = self.run_op("x", bridge.removeModel, "acme", "m1")
        self.assertTrue(removed["ok"], removed)
        only = self.run_op("o", bridge.removeModel, "acme", "m2")
        self.assertEqual(only["message"]["key"], "settings.onlyModel")
        self.assertEqual([m["id"] for m in self.view()["providers"][0]["models"]], ["m2"])

    def test_changing_a_model_id_moves_the_default(self):
        bridge = self.make_bridge()
        self.run_op("a", bridge.saveProvider, "", provider_data())
        bridge.autosaveDefault("acme", "m1")
        self.settle_field("st-default")
        self.run_op("r", bridge.saveModel, "acme", "m1", model("m1b"))
        self.assertEqual(self.view()["default_model"], {"provider": "acme", "model": "m1b"})
        self.assertEqual(bridge.defaultIndex, 0)

    def test_removing_the_default_provider_reports_the_notice(self):
        bridge = self.make_bridge()
        self.run_op("a", bridge.saveProvider, "", provider_data("acme"))
        self.run_op("b", bridge.saveProvider, "", provider_data("beta", first="b1"))
        bridge.autosaveDefault("beta", "b1")
        self.settle_field("st-default")
        result = self.run_op("x", bridge.removeProvider, "beta")
        self.assertTrue(result["ok"], result)
        self.assertEqual([n["key"] for n in result["notices"]], ["settings.defaultGone"])
        self.assertEqual(result["notices"][0]["params"], {"provider": "beta", "model": "b1"})
        self.assertIn("beta / b1", bridge.text(result["notices"][0]))
        self.assertIsNone(self.view()["default_model"])
        self.assertEqual(self.model_names(), ["acme"])
        gone = self.run_op("g", bridge.removeProvider, "beta")
        self.assertEqual(gone["message"]["key"], "settings.providerGone")

    def test_saves_made_back_to_back_do_not_overwrite_each_other(self):
        bridge = self.make_bridge()
        self.run_op("a", bridge.saveProvider, "", provider_data())
        for tag, model_id in (("m2", "m2"), ("m3", "m3"), ("m4", "m4")):
            self.results.pop(tag, None)
            bridge.saveModel(tag, "acme", "", model(model_id))
        bridge.autosaveField("st-timeout", "77")
        self.assertTrue(spin_until(lambda: all(t in self.results for t in ("m2", "m3", "m4"))))
        self.settle_field("st-timeout")
        self.assertTrue(all(self.results[t]["ok"] for t in ("m2", "m3", "m4")), self.results)
        view = self.view()
        self.assertEqual([m["id"] for m in view["providers"][0]["models"]], ["m1", "m2", "m3", "m4"])
        self.assertEqual(view["timeout"], 77)
        self.assertEqual(self.saved_events, 5)


class TestBridgeReloadDuringSave(BridgeCase, ServiceHome):

    def test_reload_while_saving_does_not_break_the_save(self):
        bridge = self.make_bridge()
        bridge.autosaveField("st-timeout", "88")
        bridge.reload()  # lands while the save is queued or running
        states = self.settle_field("st-timeout")
        self.assertEqual([s[1] for s in states], ["saving", "ok"])
        self.assertTrue(spin_until(lambda: not bridge.loading))
        self.assertEqual(bridge._sending.get("st-timeout", 0), 0)
        self.assertEqual(self.view()["timeout"], 88)
        self.assertEqual(bridge.timeout, "88")

    def test_late_read_after_a_save_is_discarded_and_repeated(self):
        bridge = self.make_bridge()
        stale = self.service.settings_view()
        bridge.autosaveField("st-timeout", "91")
        self.settle_field("st-timeout")
        bridge._on_loaded(stale, 0)  # a read that started before the save
        self.assertTrue(spin_until(lambda: bridge.timeout == "91" and not bridge.loading))
        self.assertEqual(bridge.timeout, "91")

    def test_instruction_read_errors_are_reported(self):
        bridge = self.make_bridge()
        errors = []
        bridge.loadFailed.connect(errors.append)

        def boom():
            raise RuntimeError("no instructions")

        self.service.system_instructions_view = boom
        bridge.loadInstructions()
        self.assertTrue(spin_until(lambda: errors))
        self.assertEqual(dict(errors[0])["code"], "internal_error")


class TestBridgeFields(BridgeCase, ServiceHome):

    def test_valid_number_saves_and_shows_the_indicator_states(self):
        bridge = self.make_bridge()
        bridge.autosaveField("st-timeout", "90")
        states = self.settle_field("st-timeout")
        self.assertEqual([s[1] for s in states], ["saving", "ok"])
        self.assertEqual(self.view()["timeout"], 90)
        self.assertEqual(bridge.timeout, "90")
        self.assertEqual(self.saved_events, 1)

    def test_invalid_numbers_are_flagged_and_never_saved(self):
        bridge = self.make_bridge()
        cases = [
            ("st-timeout", "", "settings.numberRequired"),
            ("st-timeout", "abc", "settings.numberInvalid"),
            ("st-timeout", "5000", "settings.outOfRange"),
            ("st-archive", "1.5", "settings.integerRequired"),
            ("st-delete", "0", "settings.outOfRange"),
        ]
        for field_id, text, key in cases:
            start = len(self.fields)
            bridge.autosaveField(field_id, text)
            self.assertEqual(self.fields[start][:2], (field_id, "error"))
            self.assertEqual(self.fields[start][2]["key"], key)
        self.assertEqual(self.saved_events, 0)
        self.assertEqual(self.view()["chat_archive_after_days"], 7)

    def test_a_value_that_equals_the_saved_one_is_not_saved_again(self):
        bridge = self.make_bridge()
        bridge.autosaveField("st-archive", "7")
        spin(150)
        self.assertEqual(self.fields, [])
        self.assertEqual(self.saved_events, 0)
        bridge.autosaveField("st-archive", "1.5")  # an error, then fixed back to the saved value
        bridge.autosaveField("st-archive", "7")
        self.assertEqual([f[1] for f in self.fields], ["error", "clear"])

    def test_lists_are_trimmed_and_come_back_normalized(self):
        bridge = self.make_bridge()
        bridge.autosaveField("st-terms", "alpha\n  beta  \n\nalpha\n")
        self.settle_field("st-terms")
        self.assertEqual(self.view()["terms"], ["alpha", "beta"])
        self.assertEqual(bridge.terms, "alpha\nbeta")
        bridge.autosaveField("st-user", "Neo")
        self.settle_field("st-user")
        self.assertEqual(bridge.user, "Neo")

    def test_automatic_title_switch(self):
        bridge = self.make_bridge()
        bridge.autosaveBool("st-autotitle", False)
        self.settle_field("st-autotitle")
        self.assertFalse(bridge.autoTitle)
        self.assertIs(self.view()["auto_title"], False)

    def test_default_model_selector(self):
        bridge = self.make_bridge()
        self.run_op("a", bridge.saveProvider, "", provider_data())
        self.run_op("m", bridge.saveModel, "acme", "", model("m2", "Two"))
        self.assertEqual([c["label"] for c in bridge.defaultChoices], ["acme / m1", "acme / Two"])
        bridge.autosaveDefault("acme", "m2")
        self.settle_field("st-default")
        self.assertEqual(bridge.defaultIndex, 1)
        start = len(self.fields)
        bridge.autosaveDefault("", "")
        self.settle_field("st-default", start=start)
        self.assertEqual(bridge.defaultIndex, -1)
        self.assertIsNone(self.view()["default_model"])

    def test_every_loose_field_has_a_slot(self):
        kinds = {definition["kind"] for definition in LOOSE_FIELDS}
        self.assertEqual(kinds, {"default", "number", "boolean", "lines"})

    def test_navigation_helpers(self):
        bridge = self.make_bridge()
        self.assertEqual(bridge.nextSection(0, 5, "ArrowDown"), 1)
        self.assertEqual(bridge.nextSection(4, 5, "ArrowRight"), 0)
        self.assertEqual(bridge.nextSection(0, 5, "ArrowUp"), 4)
        self.assertEqual(bridge.nextSection(2, 5, "End"), 4)
        self.assertEqual(bridge.nextSection(2, 5, "Home"), 0)
        self.assertEqual(bridge.nextSection(2, 5, "Tab"), -1)
        self.assertEqual(bridge.sectionForError(
            {"code": "setting_out_of_range", "params": {"field": "days to archive"}}),
            {"tab": 2, "field": "st-archive"})
        self.assertEqual(bridge.sectionForError({"code": "invalid_default_model"}),
                         {"tab": 1, "field": "st-default"})
        self.assertEqual(bridge.sectionForError({"code": "models_required", "params": {"provider": "x"}}),
                         {"tab": 0, "field": ""})
        self.assertEqual(bridge.sectionForError({"code": "nothing"}), {})
        self.assertEqual(bridge.fitSize(1400, 860), {"width": 900, "height": 640})
        self.assertEqual(bridge.fitSize(700, 500), {"width": 684, "height": 484})
        self.assertEqual(bridge.fitSize(400, 300), {"width": 384, "height": 284})
        self.assertEqual(bridge.daysNoteParams("", " 9 "), {"archive": "7", "delete": "9"})
        self.assertEqual(bridge.keyPlaceholderKey("saved"), "settings.key.placeholderSaved")
        self.assertEqual(bridge.keyPlaceholderKey("not_configured"), "")


class TestBridgeKeys(BridgeCase, ServiceHome):

    def setUp(self):
        super().setUp()
        self.make_bridge()
        self.run_op("a", self.bridge.saveProvider, "", provider_data())

    def key_status(self):
        return self.bridge.providers.item("acme")["keyStatus"]

    def test_key_is_written_and_never_comes_back(self):
        result = self.run_op("k", self.bridge.saveKey, "acme", KEY)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["key"], {"status": "saved", "storage": "keyring"})
        self.assertEqual(self.key_status(), "saved")
        self.assertEqual(self.bridge.providers.item("acme")["keyStorage"], "keyring")
        self.assertTrue(self.bridge.providers.item("acme")["hasKey"])
        self.assertEqual(self.saved_events, 2)
        self.assertEqual(keystore.read(self.home, "acme"), KEY)
        everything = repr((self.results, self.fields, self.bridge.providers._items,
                           self.bridge._view, self.bridge.defaultChoices))
        self.assertNotIn(KEY, everything)
        self.assertNotIn("config.json", everything)

    def test_key_errors_are_translated_and_the_key_is_not_quoted(self):
        result = self.run_op("k", self.bridge.saveKey, "acme", "sk bad key")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "api_key_has_space")
        self.assertIn("position 3", self.bridge.text(result["message"]))
        self.assertNotIn("sk bad key", repr(result))
        empty = self.run_op("e", self.bridge.saveKey, "acme", "   ")
        self.assertEqual(self.bridge.text(empty["message"]), "Empty API key.")
        unsaved = self.run_op("u", self.bridge.saveKey, "nobody", KEY)
        self.assertEqual(unsaved["error"]["code"], "provider_not_saved")
        self.assertEqual(self.key_status(), "not_configured")

    def test_delete_key_and_the_missing_key_error(self):
        self.run_op("k", self.bridge.saveKey, "acme", KEY)
        deleted = self.run_op("d", self.bridge.deleteKey, "acme")
        self.assertTrue(deleted["ok"], deleted)
        self.assertEqual(self.key_status(), "not_configured")
        self.assertIsNone(keystore.read(self.home, "acme"))
        again = self.run_op("d2", self.bridge.deleteKey, "acme")
        self.assertEqual(again["error"]["code"], "api_key_not_found")

    def test_key_storage_names_where_a_new_key_goes(self):
        self.assertEqual(self.bridge.keyStorage, "keyring")
        with mock.patch.object(keystore, "_keyring_backend", return_value=None):
            self.bridge.reload()
            self.assertTrue(spin_until(lambda: self.bridge.keyStorage == "file"))
            # A later save keeps the value of the confirmed view.
            self.run_op("m", self.bridge.saveModel, "acme", "", model("m2"))
            self.assertEqual(self.bridge.keyStorage, "file")

    def test_removed_provider_leaves_an_orphan_key_that_can_be_deleted(self):
        self.run_op("m", self.bridge.saveModel, "acme", "", model("m2"))
        self.run_op("k", self.bridge.saveKey, "acme", KEY)
        self.run_op("x", self.bridge.removeProvider, "acme")
        self.assertEqual(self.bridge.orphanKeys, ["acme"])
        deleted = self.run_op("d", self.bridge.deleteKey, "acme")
        self.assertTrue(deleted["ok"], deleted)
        self.assertEqual(self.bridge.orphanKeys, [])
        self.assertEqual(self.view()["orphan_keys"], [])

    def retarget(self, tag, choice, data=None, original="acme"):
        """Saves a provider change that needs the key question and answers it."""
        asked = []
        self.bridge.retargetAsked.connect(lambda token, names: asked.append((token, list(names))))
        data = data or {"name": "acme", "type": "openai", "baseURL": "https://other.example/v1",
                        "max_tokens": "", "timeout": ""}
        self.results.pop(tag, None)
        self.bridge.saveProvider(tag, original, data)
        self.assertTrue(spin_until(lambda: asked))
        self.assertNotIn(tag, self.results)  # nothing saved while the question is open
        token, names = asked[0]
        self.bridge.answerRetarget(token, choice)
        self.assertTrue(spin_until(lambda: tag in self.results), tag)
        return names, self.results[tag]

    def test_changing_the_base_url_asks_and_cancel_keeps_everything(self):
        self.run_op("k", self.bridge.saveKey, "acme", KEY)
        names, result = self.retarget("e", "cancel")
        self.assertEqual(names, ["acme"])
        self.assertEqual(result, {"ok": False, "cancelled": True, "message": "", "field": ""})
        self.assertEqual(self.key_status(), "saved")
        self.assertEqual(self.view()["providers"][0]["baseURL"], "https://api.acme.example/v1")

    def test_keep_saves_the_change_and_keeps_the_key(self):
        self.run_op("k", self.bridge.saveKey, "acme", KEY)
        _names, result = self.retarget("e", "keep")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["notices"], [])
        self.assertEqual(self.key_status(), "saved")
        self.assertEqual(self.view()["providers"][0]["baseURL"], "https://other.example/v1")
        self.assertEqual(keystore.read(self.home, "acme"), KEY)

    def test_clear_saves_the_change_and_says_so(self):
        self.run_op("k", self.bridge.saveKey, "acme", KEY)
        _names, result = self.retarget("e", "clear")
        self.assertTrue(result["ok"], result)
        self.assertEqual([n["key"] for n in result["notices"]], ["settings.key.clearedOnChange"])
        self.assertEqual(result["notices"][0]["params"], {"names": "acme"})
        self.assertEqual(self.key_status(), "not_configured")

    def test_no_key_no_question(self):
        data = {"name": "acme", "type": "anthropic", "baseURL": "https://other.example",
                "max_tokens": "", "timeout": ""}
        result = self.run_op("e", self.bridge.saveProvider, "acme", data)
        self.assertTrue(result["ok"], result)

    def test_rename_moves_the_key(self):
        self.run_op("k", self.bridge.saveKey, "acme", KEY)
        data = {"name": "renamed", "type": "openai", "baseURL": "https://api.acme.example/v1",
                "max_tokens": "", "timeout": ""}
        result = self.run_op("e", self.bridge.saveProvider, "acme", data)
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.bridge.providers.item("renamed")["keyStatus"], "saved")
        self.assertEqual(self.bridge.orphanKeys, [])

    def test_closing_the_settings_cancels_the_question(self):
        self.run_op("k", self.bridge.saveKey, "acme", KEY)
        asked, dropped = [], []
        self.bridge.retargetAsked.connect(lambda token, names: asked.append(token))
        self.bridge.retargetDropped.connect(dropped.append)
        self.state.openSettings(0)
        spin(50)
        self.bridge.saveProvider("e", "acme", {"name": "acme", "type": "openai",
                                               "baseURL": "https://other.example/v1",
                                               "max_tokens": "", "timeout": ""})
        self.assertTrue(spin_until(lambda: asked))
        self.state.closeSettings()
        self.assertTrue(spin_until(lambda: "e" in self.results))
        self.assertTrue(self.results["e"]["cancelled"])
        self.assertEqual(dropped, asked)

    def test_confirm_key_target_keep_and_clear(self):
        self.run_op("k", self.bridge.saveKey, "acme", KEY)
        config = json.loads(json.dumps(self.service.config))
        config["providers"][0]["baseURL"] = "https://hand.example/v1"
        self.service.config = config
        self.bridge.reload()
        self.assertTrue(spin_until(lambda: self.key_status() == "target_changed"))
        kept = self.run_op("t", self.bridge.confirmKeyTarget, "acme", "keep")
        self.assertEqual(kept["key"]["status"], "saved")
        self.assertEqual(self.key_status(), "saved")
        config = json.loads(json.dumps(self.service.config))
        config["providers"][0]["type"] = "anthropic"
        config["providers"][0]["baseURL"] = "https://hand.example"
        self.service.config = config
        self.bridge.reload()
        self.assertTrue(spin_until(lambda: self.key_status() == "target_changed"))
        cleared = self.run_op("t", self.bridge.confirmKeyTarget, "acme", "clear")
        self.assertEqual(cleared["key"]["status"], "not_configured")
        self.assertEqual(self.key_status(), "not_configured")
        self.assertNotIn(KEY, repr(self.results))


class TestBridgeConnection(BridgeCase, FakeProviderService):

    def setUp(self):
        super().setUp()
        self.make_bridge()

    def test_connection_ok(self):
        result = self.run_op("t", self.bridge.testConnection, "fake", "model-one")
        self.assertTrue(result["ok"], result)
        self.assertEqual((result["provider"], result["model"]), ("fake", "model-one"))
        self.assertEqual(self.fake.received[-1]["body"]["messages"][-1]["content"], "ping")

    def test_provider_error_is_verbatim_with_a_translated_label(self):
        self.fake.mode = "401"
        result = self.run_op("t", self.bridge.testConnection, "fake", "model-one")
        self.assertFalse(result["ok"])
        text = self.bridge.text(result["message"])
        self.assertTrue(text.startswith("Provider error (HTTP 401): "), text)
        self.assertIn('{"error": {"message": "invalid key ' + KEY + '"}}', text)
        self.state.setLanguage("es")
        spanish = self.bridge.text(result["message"])
        self.assertNotEqual(spanish, text)
        self.assertTrue(spanish.endswith('{"error": {"message": "invalid key ' + KEY + '"}}'))

    def test_unsaved_provider_gives_a_translated_error(self):
        result = self.run_op("t", self.bridge.testConnection, "nothing", "m")
        self.assertFalse(result["ok"])
        self.assertEqual(self.bridge.text(result["message"]), "Save the provider first.")


# ---------------------------------------------------------------------------
# The dialog in QML
# ---------------------------------------------------------------------------

# Finds items by objectName inside the dialog (the overlay is a child of the
# window, not of its content item) and drives them.
QML_HELPERS = """
function walk(item, name) {
    if (item.objectName === name && item.visible) return item
    const kids = item.children
    for (let i = 0; i < kids.length; i++) { const f = walk(kids[i], name); if (f) return f }
    return null
}
function overlayItem() {
    for (let o of data) if (String(o).indexOf("QQuickOverlay") === 0) return o
    return null
}
function find(name) { return walk(overlayItem(), name) }
function click(name) { const i = find(name); if (!i) return "missing " + name; i.clicked(); return "ok" }
function setText(name, t) { const i = find(name); if (!i) return "missing " + name; i.text = t; return "ok" }
function get(name, p) { const i = find(name); return i ? i[p] : "missing " + name }
"""


class QmlCase:
    """Mixin: the whole desktop window on top of self.service."""

    @classmethod
    def setUpClass(cls):
        gui_app()

    def open_window(self, language="en"):
        from codeveil.desktop.app import DesktopShell

        self.qt_messages = []
        previous = qInstallMessageHandler(lambda mode, ctx, text: self.qt_messages.append(text))
        self.addCleanup(qInstallMessageHandler, previous)
        self.shell = DesktopShell(language, self.service)
        self.addCleanup(self.shell.close)
        self.assertTrue(self.shell.load(), self.shell.warnings)
        self.window = self.shell.window
        self.context = self.shell.engine.rootContext()
        spin(250)
        self.bridge = self.shell.bridges["settings"]
        self.results = []
        self.field_log = []
        self.bridge.done.connect(lambda tag, result: self.results.append((tag, dict(result))))
        self.bridge.fieldStatus.connect(lambda i, k, m: self.field_log.append((i, k)))
        return self.shell

    def js(self, body):
        expression = QQmlExpression(self.context, self.window,
                                    "(function(){" + QML_HELPERS + body + "})()")
        value, _undefined = expression.evaluate()
        self.assertFalse(expression.hasError(), expression.error().toString())
        return value

    def open_settings(self, tab=-1):
        self.shell.app_state.openSettings(tab)
        self.assertTrue(spin_until(lambda: self.bridge.loaded and not self.bridge.loading))
        spin(300)

    def wait_for(self, body, timeout_ms=4000):
        return spin_until(lambda: self.js(body), timeout_ms)

    def assertQuiet(self):
        messages = [m for m in self.qt_messages if not m.startswith("QFontDatabase")]
        self.assertEqual(self.shell.warnings, [])
        self.assertEqual(messages, [])


class TestDialogQml(QmlCase, FakeProviderService):

    def test_every_section_opens_without_qml_warnings(self):
        for language in ("en", "es"):
            self.open_window(language)
            for tab in range(7):
                self.open_settings(tab)
                spin(120)
            self.shell.app_state.closeSettings()
            spin(300)
            self.assertFalse(self.shell.app_state.settingsOpen)
            self.assertQuiet()
            self.shell.close()

    def test_about_section_shows_version_repository_and_license(self):
        from codeveil import VERSION

        self.open_window("es")
        self.open_settings(6)
        self.assertEqual(self.bridge.appVersion, VERSION)
        self.assertEqual(self.bridge.repositoryUrl, "https://github.com/wSircam/codeveil")
        self.assertEqual(self.bridge.licenseName, "MIT License")
        self.assertIn("github.com/wSircam/codeveil", self.js("return get('about-repository', 'text')"))
        self.assertEqual(self.js("return get('about-license', 'text')"), "MIT License")
        self.assertQuiet()

    def test_libraries_section_lists_every_pack(self):
        from codeveil import libraries

        self.open_window("es")
        self.open_settings(5)
        catalog = self.bridge.libraryCatalog
        self.assertEqual(len(catalog), len(libraries.builtin_packs()))
        retrofit = next(item for item in catalog if item["id"] == "retrofit")
        self.assertTrue(retrofit["verified"])
        self.assertTrue(self.js("return get('library-retrofit', 'visible')"))
        self.assertTrue(self.js("return get('library-swiftdata', 'visible')"))
        self.assertQuiet()

    def test_about_links_to_the_libraries_section(self):
        self.open_window()
        self.open_settings(6)
        self.assertIn("Libraries", self.js("return get('about-libraries', 'text')"))
        self.assertQuiet()

    def test_last_used_section_is_reopened(self):
        self.open_window()
        self.open_settings(3)
        self.shell.app_state.closeSettings()
        spin(300)
        self.assertFalse(self.shell.app_state.settingsOpen)
        self.shell.app_state.openSettings(-1)
        spin(300)
        self.assertTrue(self.js("return find('st-theme') !== null"))  # the appearance section
        self.assertTrue(self.js("return find('addProviderButton') === null"))

    def test_provider_card_flow_add_edit_key_and_remove(self):
        self.open_window()
        self.open_settings(0)
        self.assertEqual(self.js("return get('edit-fake', 'text')"), "Edit")
        self.assertEqual(self.js("return click('addProviderButton')"), "ok")
        spin(200)
        self.assertEqual(self.js("return click('provider-save-button')"), "ok")  # nothing typed
        spin(100)
        self.assertEqual(self.results[-1][1]["message"]["key"], "settings.provider.invalidName")
        self.js("setText('prov-name', 'acme'); setText('prov-url', 'https://api.acme.example/v1');"
                "return setText('model-id', 'm1')")
        self.assertEqual(self.js("return click('provider-save-button')"), "ok")
        self.assertTrue(spin_until(lambda: "acme" in self.bridge.providers.names()))
        spin(300)
        # The card is open and folded: its models and its key field are there.
        self.assertEqual(self.js("return get('add-model-button', 'text')"), "+ Add model")
        self.assertEqual(self.js("return get('key-field', 'text')"), "")
        self.js("return setText('key-field', '%s')" % KEY)
        self.js("return click('key-save')")
        self.assertTrue(spin_until(lambda: self.bridge.providers.item("acme")["keyStatus"] == "saved"))
        spin(200)
        self.assertEqual(self.js("return get('key-field', 'text')"), "")  # emptied after saving
        self.assertEqual(self.js("return get('key-message', 'text')"), "Key saved.")
        self.assertEqual(self.js("return get('key-storage', 'text')"), "Stored in the system keychain.")
        self.assertEqual(self.js("return get('key-storage', 'visible')"), True)
        self.assertNotIn(KEY, repr(self.results))
        # Delete the key: first click asks, second deletes.
        self.js("return click('key-delete')")
        spin(100)
        self.assertEqual(self.bridge.providers.item("acme")["keyStatus"], "saved")
        self.assertEqual(self.js("return get('key-delete', 'text')"), "Confirm deletion")
        self.js("return click('key-delete')")
        self.assertTrue(spin_until(lambda: self.bridge.providers.item("acme")["keyStatus"] == "not_configured"))
        # Opening another card closes this one (it has no changes).
        self.js("return click('edit-fake')")
        spin(100)
        # Remove the provider with the inline confirmation.
        self.assertEqual(self.js("return click('remove-acme')"), "ok")
        spin(100)
        self.assertEqual(self.js("return click('confirm-yes-acme')"), "ok")
        self.assertTrue(spin_until(lambda: "acme" not in self.bridge.providers.names()))
        self.assertQuiet()

    def test_retarget_dialog_cancel_keep_and_clear(self):
        self.open_window()
        self.open_settings(0)
        self.js("return click('edit-fake')")
        spin(200)
        self.js("return setText('prov-url', 'https://other.example/v1')")
        self.assertEqual(self.js("return click('provider-save-button')"), "ok")
        self.assertTrue(self.wait_for("return find('retarget-text') !== null"),
                        (self.results, self.qt_messages, self.shell.warnings))
        self.assertEqual(self.js("return get('retarget-text', 'text')"),
                         "Your API key is the same and you changed the base URL. Are you sure?")
        self.assertEqual(self.js("return get('retarget-keep', 'text')"), "Keep key")
        self.assertEqual(self.js("return get('retarget-clear', 'text')"), "Clear key")
        self.assertEqual(self.js("return get('retarget-cancel', 'text')"), "Cancel")
        # Cancel: nothing saved, the card keeps the edit.
        self.js("return click('retarget-cancel')")
        self.assertTrue(self.wait_for("return find('retarget-text') === null"))
        spin(150)
        self.assertEqual(self.js("return get('prov-url', 'text')"), "https://other.example/v1")
        self.assertEqual(self.service.config["providers"][0]["baseURL"], self.fake.base_url())
        # Keep: saved, the key stays and is bound to the new URL.
        self.js("return click('provider-save-button')")
        self.assertTrue(self.wait_for("return find('retarget-keep') !== null"))
        self.js("return click('retarget-keep')")
        self.assertTrue(spin_until(
            lambda: self.service.config["providers"][0]["baseURL"] == "https://other.example/v1"))
        self.assertEqual(self.bridge.providers.item("fake")["keyStatus"], "saved")
        # Clear: the type changes and the key is deleted.
        spin(200)
        self.js("return click('edit-fake')")
        spin(200)
        self.js("return setText('prov-url', '%s')" % self.fake.base_url())
        self.js("return click('provider-save-button')")
        self.assertTrue(self.wait_for("return find('retarget-clear') !== null"))
        self.js("return click('retarget-clear')")
        self.assertTrue(spin_until(
            lambda: self.bridge.providers.item("fake")["keyStatus"] == "not_configured"))
        self.assertQuiet()

    def test_target_changed_key_section_offers_keep_and_clear(self):
        config = json.loads(json.dumps(self.service.config))
        config["providers"][0]["baseURL"] = "https://hand.example/v1"
        self.service.config = config
        self.open_window()
        self.open_settings(0)
        self.js("return click('edit-fake')")
        spin(200)
        self.assertEqual(self.js("return get('key-target-changed', 'visible')"), True)
        self.assertEqual(self.js("return get('key-keep', 'text')"), "Keep key")
        self.js("return click('key-keep')")
        self.assertTrue(spin_until(lambda: self.bridge.providers.item("fake")["keyStatus"] == "saved"))
        spin(150)
        self.assertEqual(self.js("return find('key-target-changed') === null"), True)
        self.assertQuiet()

    def test_test_connection_shows_the_result(self):
        self.open_window()
        self.open_settings(0)
        self.js("return click('edit-fake')")
        spin(200)
        self.js("return click('key-test')")
        self.assertTrue(self.wait_for("return get('test-result', 'text') !== ''"))
        self.assertTrue(self.wait_for("return get('test-result', 'text').indexOf('OK') === 0"))
        self.assertEqual(self.js("return get('test-result', 'text')"),
                         "OK: connection works with fake / model-one")
        self.fake.mode = "401"
        self.js("return click('key-test')")
        self.assertTrue(self.wait_for("return get('test-result', 'text').indexOf('Provider error') === 0"))
        self.assertIn("invalid key", self.js("return get('test-result', 'text')"))
        self.assertQuiet()

    def test_connection_test_comes_after_the_models(self):
        self.open_window()
        self.open_settings(0)
        self.js("return click('edit-fake')")
        spin(200)
        self.assertEqual(self.js("return find('key-block-fake').y < find('models-block-fake').y"), True)
        self.assertEqual(self.js("return find('models-block-fake').y < find('test-block-fake').y"), True)
        self.assertEqual(self.js("return find('key-block-fake').children[0].children.some("
                                 "k => k.objectName === 'key-test')"), False)
        self.assertEqual(self.js("return get('key-test', 'text')"), "Test")
        self.assertQuiet()

    def test_model_row_shows_name_above_its_details(self):
        config = json.loads(json.dumps(self.service.config))
        config["providers"][0]["models"][0].update({"name": "Model one", "reasoning_display": "live"})
        self.service.config = config
        self.open_window()
        self.open_settings(0)
        self.js("return click('edit-fake')")
        spin(200)
        self.assertEqual(self.js("return get('model-title-model-one', 'text')"), "Model one")
        self.assertEqual(self.js("return get('model-details-model-one', 'text')"),
                         "model-one  \u00b7  live reasoning")
        self.assertQuiet()

    def test_model_row_edit_and_remove_flow(self):
        self.open_window()
        self.open_settings(0)
        self.js("return click('edit-fake')")
        spin(200)
        self.js("return click('add-model-button')")
        spin(150)
        self.js("setText('model-id', 'model-one'); return click('model-save-button')")  # duplicate id
        spin(100)
        self.assertEqual(self.results[-1][1]["message"]["key"], "settings.model.duplicateId")
        self.js("return setText('model-id', 'model-two')")
        self.js("return click('model-save-button')")
        self.assertTrue(self.wait_for("return find('edit-model-model-two') !== null"))
        self.js("return click('remove-model-model-two')")
        spin(100)
        self.js("return click('confirm-yes-model-model-two')")
        self.assertTrue(self.wait_for("return find('edit-model-model-two') === null"))
        # The only model cannot be removed.
        self.js("return click('remove-model-model-one')")
        spin(100)
        self.assertEqual(self.js("return get('model-message-model-one', 'text')"),
                         load_language("en").t("settings.onlyModel"))
        self.assertQuiet()

    def test_closing_with_an_unsaved_card_asks_first(self):
        self.open_window()
        self.open_settings(0)
        self.js("return click('edit-fake')")
        spin(200)
        self.js("return setText('prov-name', 'renamed')")
        self.shell.app_state.closeSettings()
        spin(300)
        self.assertTrue(self.shell.app_state.settingsOpen)  # blocked: the card has changes
        self.assertEqual(self.js("return get('keep-editing-button', 'text')"), "Keep editing")
        self.js("return click('keep-editing-button')")
        spin(100)
        self.assertEqual(self.js("return find('keep-editing-button')"), None)
        self.shell.app_state.closeSettings()
        spin(200)
        self.js("return click('discard-button')")
        self.assertTrue(spin_until(lambda: not self.shell.app_state.settingsOpen))
        # Reopened: nothing is left half-edited.
        self.shell.app_state.openSettings(0)
        spin(500)
        self.assertEqual(self.js("return find('prov-name') === null"), True)
        self.shell.app_state.closeSettings()
        spin(300)
        self.assertFalse(self.shell.app_state.settingsOpen)
        self.assertQuiet()

    def test_another_card_cannot_open_while_one_has_changes(self):
        self.service.save_settings({"providers": [
            {"name": "fake", "type": "openai", "baseURL": self.fake.base_url(), "models": [{"id": "model-one"}]},
            {"name": "other", "type": "openai", "baseURL": "https://o.example/v1", "models": [{"id": "o1"}]},
        ]})
        self.open_window()
        self.open_settings(0)
        self.js("return click('edit-fake')")
        spin(150)
        self.js("return setText('prov-name', 'fake2')")
        self.js("return click('edit-other')")
        spin(150)
        self.assertEqual(self.js("return get('card-message-fake', 'text')"),
                         load_language("en").t("settings.provider.saveFirst"))
        self.assertEqual(self.js("return find('edit-other') !== null"), True)  # still collapsed
        self.assertQuiet()

    def test_loose_fields_autosave_and_show_errors(self):
        self.open_window()
        self.open_settings(1)
        self.js("setText('st-timeout', 'abc'); find('st-timeout').input.editingFinished(); return 1")
        spin(150)
        self.assertEqual(self.field_log[-1], ("st-timeout", "error"))
        self.js("setText('st-timeout', '45'); find('st-timeout').input.editingFinished(); return 1")
        self.assertTrue(spin_until(lambda: self.service.settings_view()["timeout"] == 45))
        self.open_settings(2)
        self.js("setText('st-archive', '3'); find('st-archive').input.editingFinished(); return 1")
        self.assertTrue(spin_until(lambda: self.service.settings_view()["chat_archive_after_days"] == 3))
        self.open_settings(4)
        # Typing: the text area needs the focus, then it saves after a short delay.
        typed = self.js("const a = find('st-terms'); a.input.forceActiveFocus();"
                        "a.text = 'alpha\\nbeta'; return a.input.activeFocus")
        self.assertTrue(typed)
        self.assertTrue(spin_until(lambda: self.service.settings_view()["terms"] == ["alpha", "beta"], 3000))
        self.assertQuiet()

    def test_appearance_theme_and_language(self):
        self.open_window()
        self.open_settings(3)
        state = self.shell.app_state
        state.setTheme("dark")
        spin(100)
        self.assertTrue(state.dark)
        self.assertEqual(self.js("return get('st-theme', 'current')"), "dark")
        state.setLanguage("es")
        spin(200)
        self.open_settings(0)
        self.assertEqual(self.js("return get('addProviderButton', 'text')"),
                         load_language("es").t("settings.providers.add"))
        self.assertQuiet()


if __name__ == "__main__":
    unittest.main()


class TestInstructionsBlock(QmlCase, FakeProviderService):
    """The system instructions block of the Chats section."""

    def test_block_shows_saves_warns_and_resets(self):
        self.open_window("es")
        self.open_settings(2)
        self.assertTrue(self.wait_for("return find('instructions-text') !== null"))
        # The language selector starts on the UI language.
        self.assertTrue(self.wait_for("return get('instructions-text', 'text').indexOf('Eres un asistente') === 0"))
        self.js("return setText('instructions-text', 'Only {{LANGUAGES}} here')")
        self.assertEqual(self.js("return click('instructions-save')"), "ok")
        self.assertTrue(spin_until(lambda: any(tag == "instructions" for tag, _r in self.results)))
        self.assertEqual(self.results[-1][1]["missing"],
                         ["{{EXTRA}}", "{{EXAMPLE}}", "{{TAGS}}", "{{FILE_EXAMPLE}}"])
        self.assertEqual(self.service.system_instructions_view()["es"]["custom"], "Only {{LANGUAGES}} here")
        self.assertTrue(self.wait_for("return find('instructions-missing') !== null"))
        self.assertEqual(self.js("return click('instructions-reset')"), "ok")
        self.assertTrue(spin_until(
            lambda: self.service.system_instructions_view()["es"]["custom"] is None))
        self.assertTrue(self.wait_for("return get('instructions-text', 'text').indexOf('Eres un asistente') === 0"))
        self.assertQuiet()
