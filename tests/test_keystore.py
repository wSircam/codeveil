"""Key store: keychain selection, file fallback, keys.json index and statuses.

Every test runs with the in-memory keychain of keyring_stub (installed by
conftest.py); the real OS keychain is only used by TestRealKeyring, which is
opt-in through CODEVEIL_TEST_REAL_KEYRING.
"""

from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
import uuid
from unittest import mock

import keyring_stub
from service_base import ServiceHome
from test_api import KEY

from codeveil.configuration.settings_key import MAX_KEY
from codeveil.errors import ErrorCode
from codeveil.providers import keystore
from codeveil.providers.client import ProviderError, read_api_key

TARGET = ("openai", "https://api.example.com/v1")


def provider(name="fake", url="https://api.example.com/v1", kind="openai"):
    return {"name": name, "type": kind, "baseURL": url, "models": [{"id": "m"}]}


class HomeCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name
        self.backend = keystore._load_platform_backend()

    def index(self):
        with open(os.path.join(self.home, keystore.INDEX_FILE), encoding="utf-8") as handle:
            return json.load(handle)

    def use_backend(self, backend):
        keyring_stub.install(backend)
        self.backend = backend


class TestKeyring(HomeCase):
    def test_round_trip_and_username(self):
        status = keystore.write(self.home, {}, "My-Prov", KEY, TARGET)
        self.assertEqual(status, {"status": "saved", "storage": "keyring"})
        home_id = keystore.home_id(self.home)
        self.assertEqual(str(uuid.UUID(home_id)), home_id)
        self.assertEqual(self.backend.saved(), {home_id + "/my-prov": KEY})
        self.assertEqual(keystore.read(self.home, "my-prov"), KEY)
        self.assertEqual(keystore.read(self.home, "MY-PROV"), KEY)
        self.assertTrue(keystore.delete(self.home, "My-Prov"))
        self.assertEqual(self.backend.saved(), {})
        self.assertIsNone(keystore.read(self.home, "my-prov"))
        self.assertFalse(keystore.delete(self.home, "my-prov"))

    def test_the_probe_leaves_nothing_behind(self):
        keystore.write(self.home, {}, "fake", KEY, TARGET)
        self.assertEqual(self.backend.saved(keystore.PROBE_SERVICE), {})

    def test_home_id_is_stable_and_random_per_home(self):
        keystore.write(self.home, {}, "a", KEY, TARGET)
        first = keystore.home_id(self.home)
        keystore.reset_cache()
        keystore.write(self.home, {}, "b", KEY, TARGET)
        self.assertEqual(keystore.home_id(self.home), first)
        with tempfile.TemporaryDirectory() as other:
            keystore.write(other, {}, "a", "other-key", TARGET)
            self.assertNotEqual(keystore.home_id(other), first)
            self.assertEqual(keystore.read(other, "a"), "other-key")
        self.assertEqual(keystore.read(self.home, "a"), KEY)

    def test_moving_the_home_keeps_the_keys(self):
        keystore.write(self.home, {}, "fake", KEY, TARGET)
        with tempfile.TemporaryDirectory() as parent:
            moved = os.path.join(parent, "moved")
            os.makedirs(moved)
            with open(os.path.join(self.home, keystore.INDEX_FILE), "rb") as src, \
                    open(os.path.join(moved, keystore.INDEX_FILE), "wb") as dst:
                dst.write(src.read())
            self.assertEqual(keystore.read(moved, "fake"), KEY)

    def test_index_has_no_secret_and_records_the_target(self):
        keystore.write(self.home, {}, "Fake", KEY, TARGET)
        index = self.index()
        self.assertEqual(index["version"], 1)
        self.assertEqual(index["keys"], {"fake": {
            "storage": "keyring", "type": "openai", "baseURL": "https://api.example.com/v1"}})
        with open(os.path.join(self.home, keystore.INDEX_FILE), encoding="utf-8") as handle:
            self.assertNotIn(KEY[:8], handle.read())

    def test_status_never_reads_the_backend(self):
        keystore.write(self.home, {}, "fake", KEY, TARGET)
        self.backend.fail_get = True
        with mock.patch.object(self.backend, "get_password", side_effect=AssertionError):
            self.assertEqual(keystore.status(self.home, "fake"),
                             {"status": "saved", "storage": "keyring"})
        self.assertEqual(keystore.status(self.home, "other"),
                         {"status": "not_configured", "storage": ""})

    def test_target_changed_status(self):
        keystore.write(self.home, {}, "fake", KEY, TARGET)
        self.assertEqual(keystore.status(self.home, "fake", TARGET)["status"], "saved")
        moved = ("openai", "https://evil.example/v1")
        self.assertEqual(keystore.status(self.home, "fake", moved),
                         {"status": "target_changed", "storage": "keyring"})

    def test_unreadable_is_remembered_until_the_next_save(self):
        keystore.write(self.home, {}, "fake", KEY, TARGET)
        self.backend.fail_get = True
        with self.assertRaises(keystore.KeyUnreadable):
            keystore.read(self.home, "fake")
        self.assertEqual(keystore.status(self.home, "fake")["status"], "unreadable")
        self.backend.fail_get = False
        keystore.write(self.home, {}, "fake", KEY, TARGET)
        self.assertEqual(keystore.status(self.home, "fake")["status"], "saved")

    def test_missing_entry_is_unreadable_and_can_be_deleted(self):
        keystore.write(self.home, {}, "fake", KEY, TARGET)
        self.backend.entries.clear()
        with self.assertRaises(keystore.KeyUnreadable):
            keystore.read(self.home, "fake")
        self.assertEqual(keystore.status(self.home, "fake")["status"], "unreadable")
        self.assertTrue(keystore.delete(self.home, "fake"))
        self.assertEqual(keystore.status(self.home, "fake")["status"], "not_configured")

    def test_home_from_another_machine(self):
        # The index says keyring but this machine has no usable keychain.
        keystore.write(self.home, {}, "fake", KEY, TARGET)
        self.use_backend(None)
        with self.assertRaises(keystore.KeyUnreadable):
            keystore.read(self.home, "fake")
        self.assertEqual(keystore.status(self.home, "fake")["status"], "unreadable")
        self.assertTrue(keystore.delete(self.home, "fake"))
        self.assertEqual(self.index()["keys"], {})

    def test_write_failure_keeps_the_index(self):
        keystore.write(self.home, {}, "fake", KEY, TARGET)
        keystore.reset_cache()
        self.backend.entries.clear()
        self.backend.fail_set = True
        # The probe fails too: the key goes to the file backend.
        status = keystore.write(self.home, {}, "other", KEY, TARGET)
        self.assertEqual(status["storage"], "file")
        # A backend that accepted the probe but refuses the real write.
        self.backend.fail_set = False
        keystore.reset_cache()
        keystore.open_store(self.home)
        self.backend.fail_set = True
        before = self.index()
        with self.assertRaises(keystore.KeyStoreError):
            keystore.write(self.home, {}, "third", KEY, TARGET)
        self.assertEqual(self.index(), before)

    def test_delete_refused_keeps_the_entry(self):
        keystore.write(self.home, {}, "fake", KEY, TARGET)
        self.backend.fail_delete = True
        with self.assertRaises(keystore.KeyStoreError):
            keystore.delete(self.home, "fake")
        self.assertIn("fake", self.index()["keys"])

    def test_errors_never_carry_the_key(self):
        keystore.write(self.home, {}, "fake", KEY, TARGET)
        for flag in ("fail_get", "fail_set", "fail_delete"):
            setattr(self.backend, flag, True)
        for call in (lambda: keystore.read(self.home, "fake"),
                     lambda: keystore.write(self.home, {}, "fake", KEY, TARGET),
                     lambda: keystore.delete(self.home, "fake")):
            with self.assertRaises(keystore.KeyStoreError) as caught:
                call()
            self.assertNotIn(KEY, str(caught.exception))
            self.assertIsNone(caught.exception.__cause__)


def backend_class(module, priority=5, base=keyring_stub.MemoryKeyring):
    return type("Candidate", (base,), {"__module__": module, "priority": priority})


class RaisingPriority(keyring_stub.MemoryKeyring):
    @property
    def priority(self):
        raise RuntimeError("not available")


class TestSelection(HomeCase):
    def kind(self, config=None):
        keystore.reset_cache()
        return keystore.storage_kind(self.home, config)

    def test_accepted_backend(self):
        self.assertEqual(self.kind(), "keyring")

    def test_rejected_backends_fall_back_to_the_file(self):
        for module in ("keyring.backends.fail", "keyring.backends.null",
                       "keyrings.alt.file", "keyrings.alt"):
            with self.subTest(module=module):
                self.use_backend(backend_class(module)())
                self.assertEqual(self.kind(), "file")
        self.use_backend(backend_class("somewhere", priority=0)())
        self.assertEqual(self.kind(), "file")
        self.use_backend(backend_class("somewhere", priority=0.5)())
        self.assertEqual(self.kind(), "file")
        self.use_backend(RaisingPriority())
        self.assertEqual(self.kind(), "file")
        self.use_backend(None)
        self.assertEqual(self.kind(), "file")

    def test_probe_failures_fall_back_to_the_file(self):
        for flag in ("fail_set", "fail_get", "fail_delete"):
            with self.subTest(flag=flag):
                backend = keyring_stub.MemoryKeyring()
                setattr(backend, flag, True)
                self.use_backend(backend)
                self.assertEqual(self.kind(), "file")

        class Mismatch(keyring_stub.MemoryKeyring):
            def get_password(self, service, username):
                return "something else"

        self.use_backend(Mismatch())
        self.assertEqual(self.kind(), "file")

    def test_loading_the_backend_raises(self):
        def broken():
            raise ImportError("no backend")

        keystore._load_platform_backend = broken
        self.assertEqual(self.kind(), "file")

    def test_acceptance_is_cached_per_home(self):
        calls = []
        real = keystore._load_platform_backend

        def counting():
            calls.append(1)
            return real()

        keystore._load_platform_backend = counting
        keystore.reset_cache()
        for _ in range(3):
            keystore.open_store(self.home)
        self.assertEqual(len(calls), 1)

    def test_key_storage_file_forces_the_file(self):
        self.assertEqual(self.kind({"key_storage": "file"}), "file")
        self.assertEqual(self.kind({"key_storage": "keyring"}), "keyring")
        self.assertEqual(self.kind({"key_storage": "anything"}), "keyring")
        status = keystore.write(self.home, {"key_storage": "file"}, "fake", KEY, TARGET)
        self.assertEqual(status["storage"], "file")
        self.assertEqual(self.backend.saved(), {})

    def test_changing_storage_moves_the_key(self):
        keystore.write(self.home, {}, "fake", KEY, TARGET)
        keystore.write(self.home, {"key_storage": "file"}, "fake", "new-key", TARGET)
        self.assertEqual(self.backend.saved(), {})
        self.assertEqual(keystore.read(self.home, "fake"), "new-key")
        keystore.write(self.home, {}, "fake", KEY, TARGET)
        self.assertFalse(os.path.exists(keystore.FileStore(self.home).path("fake")))
        self.assertEqual(keystore.read(self.home, "fake"), KEY)


class TestFileBackend(HomeCase):
    def setUp(self):
        super().setUp()
        self.use_backend(None)

    def test_round_trip_and_file_name(self):
        for name in ("Fake", "con", "NUL"):
            with self.subTest(name=name):
                status = keystore.write(self.home, {}, name, KEY, TARGET)
                self.assertEqual(status, {"status": "saved", "storage": "file"})
                path = os.path.join(self.home, "keys", "key-%s.txt" % name.lower())
                self.assertTrue(os.path.isfile(path))
                self.assertEqual(keystore.read(self.home, name), KEY)
                self.assertTrue(keystore.delete(self.home, name))
                self.assertFalse(os.path.exists(path))

    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_permissions(self):
        keystore.write(self.home, {}, "fake", KEY, TARGET)
        folder = os.path.join(self.home, "keys")
        self.assertEqual(stat.S_IMODE(os.stat(folder).st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(folder, "key-fake.txt")).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.home, "keys.json")).st_mode), 0o600)

    def test_every_write_makes_the_folder_private(self):
        with mock.patch.object(keystore.home_perms, "restrict_to_owner") as restrict:
            keystore.write(self.home, {}, "fake", KEY, TARGET)
        restrict.assert_called_once_with(os.path.join(self.home, "keys"))

    def test_no_key_file_when_the_folder_cannot_be_made_private(self):
        with mock.patch.object(keystore.home_perms, "restrict_to_owner",
                               side_effect=OSError(5, "denied")):
            with self.assertRaises(keystore.KeyStoreError) as caught:
                keystore.write(self.home, {}, "fake", KEY, TARGET)
        self.assertNotIn(KEY, str(caught.exception))
        self.assertFalse(os.path.exists(keystore.FileStore(self.home).path("fake")))

    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_a_loose_folder_is_made_private_again(self):
        folder = os.path.join(self.home, "keys")
        os.makedirs(folder)
        os.chmod(folder, 0o755)
        keystore.write(self.home, {}, "fake", KEY, TARGET)
        self.assertEqual(stat.S_IMODE(os.stat(folder).st_mode), 0o700)

    def test_deleted_file_is_unreadable(self):
        keystore.write(self.home, {}, "fake", KEY, TARGET)
        os.remove(keystore.FileStore(self.home).path("fake"))
        with self.assertRaises(keystore.KeyUnreadable):
            keystore.read(self.home, "fake")
        self.assertEqual(keystore.status(self.home, "fake")["status"], "unreadable")


class TestIndex(HomeCase):
    def test_missing_or_broken_index_means_no_keys(self):
        self.assertEqual(keystore.saved_names(self.home), [])
        for content in ("{broken", "[]", '{"keys": {"x": {"storage": "elsewhere"}}}',
                        '{"keys": ["x"]}'):
            with open(os.path.join(self.home, keystore.INDEX_FILE), "w", encoding="utf-8") as h:
                h.write(content)
            self.assertEqual(keystore.saved_names(self.home), [])
            self.assertEqual(keystore.status(self.home, "x")["status"], "not_configured")

    def test_saved_names(self):
        keystore.write(self.home, {}, "B", KEY, TARGET)
        keystore.write(self.home, {}, "a", KEY, TARGET)
        self.assertEqual(keystore.saved_names(self.home), ["a", "b"])
        keystore.delete(self.home, "b")
        self.assertEqual(keystore.saved_names(self.home), ["a"])


class TestThroughTheService(ServiceHome):
    def setUp(self):
        super().setUp()
        self.call(self.service.save_settings, {
            "providers": [provider()], "default_model": None, "timeout": 60,
            "chat_archive_after_days": 5, "chat_delete_after_archived_days": 40,
            "terms": [], "user": []})
        self.backend = keystore._load_platform_backend()

    def save_key(self, key=KEY, expected=200):
        return self.call(self.service.save_key, {"provider": "fake", "key": key},
                         expected=expected)

    def test_legacy_key_file_is_ignored(self):
        legacy = os.path.join(self.home, "api_key_fake.txt")
        orphan = os.path.join(self.home, "api_key_gone.txt")
        for path in (legacy, orphan):
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(KEY + "\n")
        view = self.call(self.service.settings_view)
        self.assertEqual(view["providers"][0]["key"], {"status": "not_configured", "storage": ""})
        self.assertEqual(view["orphan_keys"], [])
        with self.assertRaises(ProviderError) as caught:
            read_api_key(self.home, "fake")
        self.assertEqual(caught.exception.code, ErrorCode.API_KEY_MISSING)
        self.call(self.service.delete_key, "fake", expected=404)
        self.save_key()
        self.call(self.service.delete_key, "fake")
        self.assertTrue(os.path.isfile(legacy))
        self.assertTrue(os.path.isfile(orphan))

    def test_environment_variable_is_ignored(self):
        with mock.patch.dict(os.environ, {"CODEVEIL_API_KEY_FAKE": KEY}):
            self.assertEqual(self.call(self.service.settings_view)["providers"][0]["key"]["status"],
                             "not_configured")
            self.assertFalse(self.service.key_configured("fake"))
            with self.assertRaises(ProviderError) as caught:
                read_api_key(self.home, "fake")
            self.assertEqual(caught.exception.code, ErrorCode.API_KEY_MISSING)

    def test_max_key(self):
        self.assertEqual(MAX_KEY, 1024)
        # Windows Credential Manager: 2560 bytes, keyring stores UTF-16-LE.
        self.assertLessEqual(len(("~" * MAX_KEY).encode("utf-16-le")), 2560)
        self.save_key("k" * MAX_KEY)
        self.assertEqual(read_api_key(self.home, "fake"), "k" * MAX_KEY)
        response = self.save_key("k" * (MAX_KEY + 1), expected=400)
        self.assertEqual(response["error"]["code"], ErrorCode.API_KEY_TOO_LONG)
        self.assertEqual(response["error"]["params"], {"max": 1024})

    def test_view_names_where_a_new_key_goes(self):
        self.assertEqual(self.call(self.service.settings_view)["key_storage"], "keyring")
        with mock.patch.object(keystore, "_keyring_backend", return_value=None):
            self.assertEqual(self.call(self.service.settings_view)["key_storage"], "file")

    def test_orphans_come_from_the_index(self):
        self.save_key()
        self.call(self.service.save_settings, {
            "providers": [provider("other")], "default_model": None, "timeout": 60,
            "chat_archive_after_days": 5, "chat_delete_after_archived_days": 40,
            "terms": [], "user": []})
        self.assertEqual(self.call(self.service.settings_view)["orphan_keys"], ["fake"])

    def test_store_failure(self):
        keystore.open_store(self.home)  # accepted while it works
        self.backend.fail_set = True
        response = self.save_key(expected=500)
        self.assertEqual(response["error"]["code"], ErrorCode.API_KEY_STORE_FAILED)
        self.assertNotIn(KEY, self.responses)

    def test_delete_failure(self):
        self.save_key()
        self.backend.fail_delete = True
        response = self.call(self.service.delete_key, "fake", expected=500)
        self.assertEqual(response["error"]["code"], ErrorCode.API_KEY_DELETE_FAILED)

    def test_unreadable_blocks_sending(self):
        self.save_key()
        self.assertTrue(self.service.key_configured("fake"))
        self.backend.fail_get = True
        with self.assertRaises(ProviderError) as caught:
            read_api_key(self.home, "fake")
        self.assertEqual(caught.exception.code, ErrorCode.API_KEY_UNREADABLE)
        self.assertNotIn(KEY, str(caught.exception))
        self.assertFalse(self.service.key_configured("fake"))
        view = self.call(self.service.settings_view)
        self.assertEqual(view["providers"][0]["key"], {"status": "unreadable", "storage": "keyring"})
        self.backend.fail_get = False
        self.call(self.service.delete_key, "fake")
        self.assertEqual(self.call(self.service.settings_view)["providers"][0]["key"]["status"],
                         "not_configured")

    def test_hand_edited_target_is_reported(self):
        self.save_key()
        path = os.path.join(self.home, "config.json")
        with open(path, encoding="utf-8") as handle:
            raw = json.load(handle)
        raw["providers"][0]["baseURL"] = "https://evil.example/v1"
        self.service.config = dict(self.service.config, providers=raw["providers"])
        view = self.call(self.service.settings_view)
        self.assertEqual(view["providers"][0]["key"]["status"], "target_changed")
        self.assertFalse(self.service.key_configured("fake"))
        self.assertFalse(self.call(self.service.config_json)["providers"][0]["key_configured"])

    def test_key_never_in_index_view_or_output(self):
        self.save_key()
        self.call(self.service.settings_view)
        self.call(self.service.config_json)
        with open(os.path.join(self.home, keystore.INDEX_FILE), encoding="utf-8") as handle:
            index = handle.read()
        for fragment in (KEY, KEY[:8], KEY[-4:]):
            self.assertNotIn(fragment, index)
            self.assertNotIn(fragment, self.responses)
            self.assertNotIn(fragment, self.output)


@unittest.skipUnless(os.environ.get("CODEVEIL_TEST_REAL_KEYRING"),
                     "set CODEVEIL_TEST_REAL_KEYRING=1 to use the real system keychain")
class TestRealKeyring(unittest.TestCase):
    """Writes, reads and deletes one entry in the real keychain of this OS
    under a random home_id (manual check before a release)."""

    def setUp(self):
        from conftest import _REAL_BACKEND

        self.real = _REAL_BACKEND
        keystore._load_platform_backend = _REAL_BACKEND
        keystore.reset_cache()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name

    def test_round_trip(self):
        self.assertEqual(keystore.storage_kind(self.home), "keyring")
        value = "codeveil-test-" + uuid.uuid4().hex
        try:
            status = keystore.write(self.home, {}, "real-test", value, TARGET)
            self.assertEqual(status, {"status": "saved", "storage": "keyring"})
            self.assertEqual(keystore.read(self.home, "real-test"), value)
        finally:
            keystore.delete(self.home, "real-test")
        user = "%s/real-test" % keystore.home_id(self.home)
        self.assertIsNone(self.real().get_password(keystore.SERVICE, user))


if __name__ == "__main__":
    unittest.main()
