"""CODEVEIL_HOME hardening: Temp rejected, new homes private, loose homes warned."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from codeveil import home_perms  # noqa: E402
from codeveil.chat import chats  # noqa: E402
from codeveil.chat.chats import ChatError, check_paths  # noqa: E402
from codeveil.errors import ErrorCode  # noqa: E402
from codeveil.ui_logic.startup import home_notice  # noqa: E402

WINDOWS = sys.platform == "win32"


class _Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = self._tmp.name


class TestHomeInTemp(_Base):

    def test_home_inside_temp_is_rejected(self):
        home = os.path.join(self.base, "home")
        with mock.patch.object(chats, "_temp_dir", return_value=self.base):
            with self.assertRaises(ChatError) as caught:
                check_paths(home)
        self.assertEqual(caught.exception.code, ErrorCode.PATHS_HOME_IN_TEMP)
        self.assertFalse(os.path.exists(home))

    def test_the_temp_folder_itself_is_rejected(self):
        with mock.patch.object(chats, "_temp_dir", return_value=self.base):
            with self.assertRaises(ChatError) as caught:
                check_paths(self.base)
        self.assertEqual(caught.exception.code, ErrorCode.PATHS_HOME_IN_TEMP)

    def test_real_temp_dir_is_rejected(self):
        with self.assertRaises(ChatError) as caught:
            check_paths(os.path.join(tempfile.gettempdir(), "codeveil-home-test-missing"))
        self.assertEqual(caught.exception.code, ErrorCode.PATHS_HOME_IN_TEMP)

    def test_case_differences_still_match_on_windows(self):
        if not WINDOWS:
            self.skipTest("Windows paths are case-insensitive")
        home = os.path.join(self.base.upper(), "home")
        with mock.patch.object(chats, "_temp_dir", return_value=self.base.lower()):
            with self.assertRaises(ChatError):
                check_paths(home)

    def test_allow_temp_skips_the_check(self):
        home = os.path.join(self.base, "home")
        with mock.patch.object(chats, "_temp_dir", return_value=self.base):
            self.assertIsNone(check_paths(home, allow_temp=True))
        self.assertTrue(os.path.isdir(home))

    def test_outside_temp_passes(self):
        other = os.path.join(self.base, "other")
        os.makedirs(other)
        with mock.patch.object(chats, "_temp_dir", return_value=other):
            self.assertIsNone(check_paths(os.path.join(self.base, "home")))


class TestEnsureHome(_Base):

    def test_creates_a_missing_home_and_reports_it(self):
        home = os.path.join(self.base, "a", "home")
        self.assertTrue(home_perms.ensure_home(home))
        self.assertTrue(os.path.isdir(home))
        self.assertFalse(home_perms.ensure_home(home))

    def test_existing_folder_is_never_changed(self):
        with mock.patch.object(home_perms, "restrict_to_owner") as restrict:
            self.assertFalse(home_perms.ensure_home(self.base))
        restrict.assert_not_called()

    def test_check_paths_creates_the_home_private(self):
        home = os.path.join(self.base, "home")
        with mock.patch.object(chats, "_temp_dir", return_value=os.path.join(self.base, "t")):
            check_paths(home)
        self.assertTrue(os.path.isdir(home))
        self.assertFalse(home_perms.loose_permissions(home))

    def test_missing_folder_is_not_loose(self):
        self.assertFalse(home_perms.loose_permissions(os.path.join(self.base, "missing")))


@unittest.skipIf(WINDOWS, "POSIX permission bits")
class TestPosix(_Base):

    def test_new_home_is_0o700(self):
        home = os.path.join(self.base, "home")
        old = os.umask(0)
        try:
            home_perms.ensure_home(home)
        finally:
            os.umask(old)
        self.assertEqual(os.stat(home).st_mode & 0o777, 0o700)

    def test_loose_existing_folder_is_reported_and_kept(self):
        os.chmod(self.base, 0o755)
        self.assertTrue(home_perms.loose_permissions(self.base))
        check_paths(self.base, allow_temp=True)
        self.assertEqual(os.stat(self.base).st_mode & 0o777, 0o755)

    def test_private_folder_is_not_loose(self):
        os.chmod(self.base, 0o700)
        self.assertFalse(home_perms.loose_permissions(self.base))


@unittest.skipUnless(WINDOWS, "Windows ACLs")
class TestWindows(_Base):

    def grant_everyone_read(self, path):
        subprocess.run(["icacls", path, "/grant", "*S-1-1-0:(OI)(CI)R"],
                       check=True, capture_output=True)

    def test_new_home_acl_has_only_the_user_and_system(self):
        home = os.path.join(self.base, "home")
        home_perms.ensure_home(home)
        api = home_perms._api()
        user = home_perms._current_user_sid(api)
        protected, entries = home_perms.win_dacl(home)
        self.assertTrue(protected)
        self.assertEqual(sorted(sid for _, _, _, sid in entries),
                         sorted([user, home_perms.SID_SYSTEM]))
        for ace_type, flags, mask, _ in entries:
            self.assertEqual(ace_type, home_perms.ACCESS_ALLOWED_ACE_TYPE)
            self.assertEqual(flags & 0x3, 0x3)  # inherited by files and folders
            self.assertEqual(mask, home_perms.FILE_ALL_ACCESS)

    def test_children_inherit_the_private_acl(self):
        home = os.path.join(self.base, "home")
        home_perms.ensure_home(home)
        self.grant_everyone_read(self.base)  # the parent becomes loose
        chats_dir = os.path.join(home, "chats")
        os.makedirs(chats_dir)
        self.assertFalse(home_perms.loose_permissions(home))
        self.assertFalse(home_perms.loose_permissions(chats_dir))

    def assert_private(self, path):
        api = home_perms._api()
        user = home_perms._current_user_sid(api)
        _, entries = home_perms.win_dacl(path)
        self.assertEqual(sorted({sid for _, _, _, sid in entries}),
                         sorted({user, home_perms.SID_SYSTEM}))
        self.assertFalse(home_perms.loose_permissions(path))

    def test_key_file_is_private_in_a_loose_home(self):
        from codeveil.providers import keystore
        import keyring_stub

        keyring_stub.install(None)  # no keychain: the file fallback
        self.grant_everyone_read(self.base)  # a home other accounts can read
        self.assertTrue(home_perms.loose_permissions(self.base))
        keystore.write(self.base, {}, "fake", "sk-synthetic-0000", ("openai", "https://x.test"))
        folder = os.path.join(self.base, "keys")
        protected, _ = home_perms.win_dacl(folder)
        self.assertTrue(protected)
        self.assert_private(folder)
        self.assert_private(keystore.FileStore(self.base).path("fake"))

    def test_everyone_ace_is_loose_and_kept(self):
        self.grant_everyone_read(self.base)
        self.assertTrue(home_perms.loose_permissions(self.base))
        check_paths(self.base, allow_temp=True)
        _, entries = home_perms.win_dacl(self.base)
        self.assertIn(home_perms.SID_EVERYONE, [sid for _, _, _, sid in entries])

    def test_users_group_ace_is_loose(self):
        subprocess.run(["icacls", self.base, "/grant", "*S-1-5-32-545:(RX)"],
                       check=True, capture_output=True)
        self.assertTrue(home_perms.loose_permissions(self.base))

    def test_private_temp_folder_is_not_loose(self):
        self.assertFalse(home_perms.loose_permissions(self.base))


class TestHomeNotice(unittest.TestCase):

    def test_loose_home_gives_the_notice(self):
        notice = home_notice(True, "/x/home")
        self.assertEqual(notice.key, "startup.homePermsLoose")
        self.assertEqual(notice.params, {"path": "/x/home"})

    def test_private_home_gives_none(self):
        self.assertIsNone(home_notice(False, "/x/home"))


class TestStartupBridgeNotice(_Base):

    def make(self, loose):
        try:
            from codeveil.desktop.appstate import AppState
            from codeveil.desktop.bridge.context import AppEvents, BridgeContext
            from codeveil.desktop.bridge.startup import StartupBridge
            from codeveil.desktop.bridge.tasks import TaskRunner
            from codeveil.desktop.i18n import Translator
        except ImportError:
            self.skipTest("PySide6 is not installed")
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from test_desktop_shell import gui_app
        gui_app()
        service = mock.Mock()
        service.home = self.base
        service.config_json.return_value = {}
        ctx = BridgeContext(service, TaskRunner(), AppState(Translator("en")), AppEvents())
        with mock.patch("codeveil.desktop.bridge.startup.loose_permissions",
                        return_value=loose), \
                mock.patch("codeveil.desktop.bridge.startup.log_event") as logged:
            bridge = StartupBridge(ctx)
        return bridge, logged

    def test_loose_home_reaches_the_bridge_and_the_log(self):
        bridge, logged = self.make(True)
        self.assertEqual(bridge.homeNotice,
                         {"key": "startup.homePermsLoose", "params": {"path": self.base}})
        self.assertTrue(logged.called)
        self.assertNotIn(self.base, logged.call_args[0][0])

    def test_private_home_has_no_notice(self):
        bridge, logged = self.make(False)
        self.assertIsNone(bridge.homeNotice)
        logged.assert_not_called()


if __name__ == "__main__":
    unittest.main()
