"""A saved API key is bound to the provider's type and baseURL.

- Target binding: a key whose recorded target differs from the provider's
  current one (config.json edited by hand) is reported as target_changed
  and never read or sent; Keep records the current target, Clear deletes.
- Settings retarget: covered in test_settings.TestKeyRetarget.
- Rename: the saved key moves to the new name; a store failure keeps the
  old entry; rename plus a target change goes through the confirmation.
- ui_logic: the save queue turns the 409 into a pending confirmation and
  the resend carries the choice; a rename travels as `renamed`.
"""

from __future__ import annotations

import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import KEY  # noqa: E402
from test_settings import BaseSettings, provider_payload, settings_payload  # noqa: E402

from codeveil.errors import ErrorCode, AppError  # noqa: E402
from codeveil.providers import keystore  # noqa: E402
from codeveil.providers.client import ProviderError, key_target, read_api_key, resolve  # noqa: E402
from codeveil.ui_logic import settings as st  # noqa: E402
from codeveil.ui_logic.messages import msg  # noqa: E402

ONE = "https://api.one.example/v1"


class TestTargetBinding(BaseSettings):
    def setUp(self):
        super().setUp()
        self.save(settings_payload(provider_payload("fake", ONE)))
        self.call(self.service.save_key, {"provider": "fake", "key": KEY})

    def hand_edit(self, url="https://evil.example/v1", kind="openai"):
        """What a hand edit of config.json followed by a restart looks like."""
        config = copy.deepcopy(self.service.config)
        config["providers"][0]["baseURL"] = url
        config["providers"][0]["type"] = kind
        self.service.config = config

    def status(self):
        view = self.call(self.service.settings_view)
        return view["providers"][0]["key"]["status"]

    def test_index_records_the_target(self):
        self.assertEqual(keystore.entry(self.home, "fake")["type"], "openai")
        self.assertEqual(keystore.entry(self.home, "fake")["baseURL"], ONE)
        self.assertEqual(self.status(), "saved")
        target = resolve(self.service.config, "fake")
        self.assertEqual(read_api_key(self.home, "fake", target.key_target), KEY)

    def test_hand_edit_blocks_the_key(self):
        self.hand_edit()
        self.assertEqual(self.status(), "target_changed")
        self.assertFalse(self.service.key_configured("fake"))
        target = resolve(self.service.config, "fake")
        backend = keystore._load_platform_backend()
        backend.fail_get = True  # the backend is not even read
        with self.assertRaises(ProviderError) as caught:
            read_api_key(self.home, "fake", target.key_target)
        self.assertEqual(caught.exception.code, ErrorCode.API_KEY_TARGET_CHANGED)
        self.assertNotIn(KEY, str(caught.exception))
        backend.fail_get = False
        test = self.call(self.service.test_connection, {"provider": "fake", "model": "model-one"})
        self.assertFalse(test["ok"])
        self.assertEqual(test["error"]["code"], "api_key_target_changed")

    def test_type_only_hand_edit_blocks_the_key(self):
        self.hand_edit(url="https://api.one.example", kind="anthropic")
        self.assertEqual(self.status(), "target_changed")

    def test_keep_records_the_current_target(self):
        self.hand_edit()
        result = self.call(self.service.confirm_key_target, "fake", "keep")
        self.assertEqual(result["key"]["status"], "saved")
        self.assertEqual(keystore.entry(self.home, "fake")["baseURL"], "https://evil.example/v1")
        target = resolve(self.service.config, "fake")
        self.assertEqual(read_api_key(self.home, "fake", target.key_target), KEY)
        self.assertNotIn(KEY, self.responses)

    def test_clear_deletes_the_key(self):
        self.hand_edit()
        result = self.call(self.service.confirm_key_target, "fake", "clear")
        self.assertEqual(result["key"], {"status": "not_configured", "storage": ""})
        self.assertIsNone(keystore.entry(self.home, "fake"))
        self.assertEqual(keystore._load_platform_backend().saved(), {})

    def test_bad_choice_and_missing_key(self):
        bad = self.call(self.service.confirm_key_target, "fake", "maybe", expected=400)
        self.assertEqual(bad["error"]["code"], "invalid_settings")
        self.call(self.service.delete_key, "fake")
        gone = self.call(self.service.confirm_key_target, "fake", "keep", expected=404)
        self.assertEqual(gone["error"]["code"], "api_key_not_found")

    def test_key_target_matches_what_resolve_uses(self):
        item = {"name": "x", "baseURL": " https://h.example/v1/ ", "models": ["m"]}
        self.assertEqual(key_target(item), ("openai", "https://h.example/v1"))
        self.assertEqual(resolve({"providers": [item]}).key_target, key_target(item))


class TestRename(BaseSettings):
    def setUp(self):
        super().setUp()
        self.save(settings_payload(provider_payload("fake", ONE)))
        self.call(self.service.save_key, {"provider": "fake", "key": KEY})

    def rename(self, url=ONE, kind="openai", expected=200, **extra):
        data = settings_payload(provider_payload("renamed", url, kind=kind),
                                renamed={"from": "fake", "to": "renamed"}, **extra)
        return self.save(data, expected=expected)

    def test_same_target_moves_the_key(self):
        response = self.rename()
        self.assertEqual(response["keys_cleared"], [])
        self.assertIsNone(keystore.entry(self.home, "fake"))
        self.assertEqual(keystore.read(self.home, "renamed"), KEY)
        self.assertEqual(response["settings"]["providers"][0]["key"]["status"], "saved")
        self.assertEqual(response["settings"]["orphan_keys"], [])
        user = "%s/renamed" % keystore.home_id(self.home)
        self.assertEqual(keystore._load_platform_backend().saved(), {user: KEY})

    def test_without_renamed_the_key_stays_as_an_orphan(self):
        response = self.save(settings_payload(provider_payload("renamed", ONE)))
        self.assertEqual(response["settings"]["orphan_keys"], ["fake"])

    def test_store_failure_keeps_the_old_entry(self):
        before = self.config_on_disk()
        keystore._load_platform_backend().fail_set = True
        response = self.rename(expected=500)
        self.assertEqual(response["error"]["code"], "api_key_store_failed")
        self.assertEqual(self.config_on_disk(), before)
        keystore._load_platform_backend().fail_set = False
        self.assertEqual(keystore.read(self.home, "fake"), KEY)
        self.assertIsNone(keystore.entry(self.home, "renamed"))

    def test_rename_and_target_change_asks_for_the_new_name(self):
        response = self.rename(url="https://new.example/v1", expected=409)
        self.assertEqual(response["error"]["params"], {"names": "renamed"})
        self.assertEqual(keystore.read(self.home, "fake"), KEY)

    def test_rename_and_keep_moves_and_records_the_new_target(self):
        response = self.rename(url="https://new.example/v1", key_retarget={"renamed": "keep"})
        self.assertEqual(response["keys_cleared"], [])
        self.assertIsNone(keystore.entry(self.home, "fake"))
        self.assertEqual(keystore.entry(self.home, "renamed")["baseURL"], "https://new.example/v1")
        self.assertEqual(keystore.read(self.home, "renamed"), KEY)

    def test_rename_and_clear_deletes_the_old_entry(self):
        response = self.rename(url="https://new.example/v1", key_retarget={"renamed": "clear"})
        self.assertEqual(response["keys_cleared"], ["renamed"])
        self.assertEqual(keystore.saved_names(self.home), [])
        self.assertEqual(keystore._load_platform_backend().saved(), {})

    def test_unreadable_key_stays_under_the_old_name(self):
        keystore._load_platform_backend().entries.clear()
        response = self.rename()
        self.assertEqual(response["settings"]["orphan_keys"], ["fake"])
        self.assertIsNone(keystore.entry(self.home, "renamed"))


def confirmed():
    return {
        "providers": [{"name": "a", "type": "openai", "baseURL": ONE,
                       "models": [{"id": "m1"}], "max_tokens": None, "timeout": None}],
        "default_model": None, "timeout": 60, "terms": [], "user": [],
    }


class TestSaveQueueRetarget(unittest.TestCase):
    def change(self, **data):
        base = {"name": "a", "type": "openai", "baseURL": "https://new.example/v1",
                "max_tokens": "", "timeout": ""}
        base.update(data)
        return {"type": "provider", "original": "a", "data": base}

    def test_conflict_becomes_a_pending_confirmation(self):
        sent = []

        def send(body):
            sent.append(copy.deepcopy(body))
            if "key_retarget" not in body:
                raise AppError(ErrorCode.API_KEY_RETARGET_CONFIRM, "confirm",
                               {"names": "a"}, status=409)
            return {"settings": confirmed(), "keys_cleared": ["a"]}

        queue = st.SaveQueue(confirmed(), send)
        change = self.change()
        result = queue.save(change)
        self.assertEqual(result, {"notice": [], "confirm": {"names": ["a"]}})
        resent = st.with_retarget_choice(change, result["confirm"], "clear")
        self.assertNotIn("key_retarget", change)
        result = queue.save(resent)
        self.assertEqual(sent[-1]["key_retarget"], {"a": "clear"})
        self.assertEqual(result["notice"], [msg("settings.key.clearedOnChange", names="a")])

    def test_other_errors_still_raise(self):
        def send(body):
            raise AppError(ErrorCode.INVALID_SETTINGS, "bad")

        with self.assertRaises(AppError):
            st.SaveQueue(confirmed(), send).save(self.change())

    def test_bad_choice(self):
        with self.assertRaises(ValueError):
            st.with_retarget_choice(self.change(), {"names": ["a"]}, "cancel")

    def test_rename_travels_in_the_body(self):
        plan = st.apply_settings_change(confirmed(), self.change(name="b", baseURL=ONE))
        self.assertEqual(plan.body["renamed"], {"from": "a", "to": "b"})
        plan = st.apply_settings_change(confirmed(), self.change(baseURL=ONE))
        self.assertNotIn("renamed", plan.body)

    def test_confirmation_from_an_error_object(self):
        self.assertEqual(st.retarget_confirmation(
            {"code": "api_key_retarget_confirm", "params": {"names": "a, b"}}),
            {"names": ["a", "b"]})
        self.assertIsNone(st.retarget_confirmation({"code": "invalid_settings"}))


if __name__ == "__main__":
    unittest.main()
