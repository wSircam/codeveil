"""Runtime lifecycle of the desktop app: task pools, shutdown, single
instance lock, local log, startup errors and the --self-test smoke test.

Every test uses a temporary CODEVEIL_HOME: the real user's lock and log are
never touched.
"""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from codeveil import logs  # noqa: E402
from codeveil.desktop.instance import InstanceLock  # noqa: E402
from codeveil.errors import AppError, ErrorCode  # noqa: E402

try:
    import PySide6  # noqa: F401

    HAVE_QT = True
except ImportError:  # pragma: no cover
    HAVE_QT = False

if HAVE_QT:
    from PySide6.QtCore import QThreadPool

    from codeveil.desktop.bridge.tasks import TaskRunner
    from tests.test_desktop_shell import gui_app, spin_until

SECRET = "class SecretRepository { val token = 42 }"


class TempHome(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="codeveil-test-")
        self.addCleanup(shutil.rmtree, self.home, True)


class TestLocalLog(TempHome):

    def tearDown(self):
        logs.stop_logging()

    def _raise_nested(self):
        try:
            raise ValueError(SECRET)
        except ValueError as inner:
            raise AppError(ErrorCode.PROVIDER_ERROR, SECRET) from inner

    def test_logs_class_code_and_frames_but_no_message(self):
        path = logs.setup_logging(self.home)
        self.assertEqual(str(path), os.path.join(self.home, "logs", "codeveil.log"))
        try:
            self._raise_nested()
        except AppError as error:
            logs.log_exception(error, "task failed")
        logs.stop_logging()
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("codeveil.errors.AppError code=%s" % ErrorCode.PROVIDER_ERROR, text)
        self.assertIn("caused by builtins.ValueError", text)
        self.assertIn("_raise_nested", text)
        self.assertNotIn("Secret", text)
        self.assertNotIn("token", text)

    def test_without_setup_nothing_is_written_or_printed(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            logs.log_exception(RuntimeError(SECRET))
        self.assertEqual(err.getvalue(), "")
        self.assertFalse(os.path.exists(os.path.join(self.home, "logs")))

    def test_log_is_size_capped(self):
        path = logs.setup_logging(self.home)
        for _ in range(4000):
            logs.log_event("x" * 200)
        logs.stop_logging()
        self.assertLessEqual(os.path.getsize(path), logs.MAX_BYTES)
        files = os.listdir(os.path.dirname(path))
        self.assertLessEqual(len(files), logs.BACKUP_COUNT + 1)


class TestInstanceLock(TempHome):

    def test_second_lock_on_the_same_home_fails(self):
        first = InstanceLock(self.home)
        second = InstanceLock(self.home)
        self.addCleanup(first.release)
        self.addCleanup(second.release)
        self.assertTrue(first.acquire())
        self.assertFalse(second.acquire())
        first.release()
        self.assertTrue(second.acquire())

    def test_leftover_lock_file_is_not_stale(self):
        with open(os.path.join(self.home, "codeveil.lock"), "w") as handle:
            handle.write("old")
        with InstanceLock(self.home) as lock:
            self.assertTrue(lock.acquire())
            self.assertTrue(lock.held)
        self.assertFalse(lock.held)

    def test_lock_is_released_when_the_process_dies(self):
        script = (
            "import sys, time; sys.path.insert(0, %r)\n"
            "from codeveil.desktop.instance import InstanceLock\n"
            "lock = InstanceLock(%r); print(lock.acquire(), flush=True); time.sleep(30)\n"
            % (ROOT, self.home))
        child = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(child.stdout.readline().strip(), "True")
            self.assertFalse(InstanceLock(self.home).acquire())
        finally:
            child.kill()
            child.wait()
            child.stdout.close()
        lock = InstanceLock(self.home)
        self.addCleanup(lock.release)
        self.assertTrue(lock.acquire())


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestTaskPools(TempHome):

    def setUp(self):
        super().setUp()
        gui_app()

    def test_short_pool_has_a_sane_minimum(self):
        TaskRunner()
        self.assertGreaterEqual(QThreadPool.globalInstance().maxThreadCount(), 4)

    def test_long_tasks_do_not_starve_short_tasks(self):
        short, long_ = QThreadPool(), QThreadPool()
        short.setMaxThreadCount(1)
        long_.setMaxThreadCount(2)
        runner = TaskRunner(pool=short, long_pool=long_)
        release = threading.Event()
        self.addCleanup(lambda: (release.set(), runner.wait_for_done(5000)))
        for _ in range(4):
            runner.run(lambda: release.wait(10), long=True)
        results = []
        runner.run(lambda: "short", results.append)
        self.assertTrue(spin_until(lambda: results == ["short"], 3000))
        self.assertEqual(long_.activeThreadCount(), 2)
        release.set()
        self.assertTrue(runner.wait_for_done(5000))

    def test_wait_for_done_is_bounded_on_both_pools(self):
        runner = TaskRunner(pool=QThreadPool(), long_pool=QThreadPool())
        release = threading.Event()
        runner.run(lambda: release.wait(10), long=True)
        self.assertFalse(runner.wait_for_done(100))
        release.set()
        self.assertTrue(runner.wait_for_done(5000))

    def test_worker_failure_is_logged(self):
        runner = TaskRunner(pool=QThreadPool(), long_pool=QThreadPool())
        errors = []

        def boom():
            raise KeyError(SECRET)

        with mock.patch("codeveil.desktop.bridge.tasks.log_exception") as logged:
            runner.run(boom, None, errors.append)
            self.assertTrue(spin_until(lambda: errors, 3000))
        self.assertEqual(errors[0]["code"], ErrorCode.INTERNAL_ERROR)
        self.assertIsInstance(logged.call_args[0][0], KeyError)

    def test_shutdown_drops_callbacks(self):
        runner = TaskRunner(pool=QThreadPool(), long_pool=QThreadPool())
        release = threading.Event()
        called = []
        runner.run(lambda: release.wait(10), called.append, called.append)
        runner.shutdown()
        ran = []
        runner.run(lambda: ran.append(1), called.append)  # still runs, no callback
        release.set()
        self.assertTrue(runner.wait_for_done(5000))
        spin_until(lambda: False, 200)
        self.assertEqual(called, [])
        self.assertEqual(ran, [1])

    def test_emit_on_deleted_runner_does_not_raise(self):
        import shiboken6

        pool = QThreadPool()
        runner = TaskRunner(pool=pool, long_pool=QThreadPool())
        release = threading.Event()
        runner.run(lambda: release.wait(10), lambda _r: None, on_event=lambda *a: None)
        shiboken6.delete(runner)
        release.set()
        self.assertTrue(pool.waitForDone(5000))


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestShellClose(TempHome):

    def test_close_is_bounded_and_reports_running_tasks(self):
        gui_app()
        from codeveil.desktop.app import DesktopShell

        shell = DesktopShell("en")
        self.assertTrue(shell.load(), shell.warnings)
        shell.tasks._long_pool = QThreadPool()
        release = threading.Event()
        shell.tasks.run(lambda: release.wait(10), long=True)
        try:
            self.assertFalse(shell.close(wait_ms=100))
            self.assertIsNone(shell.window)
            self.assertFalse(shell.close())  # idempotent
        finally:
            release.set()
            shell.tasks.wait_for_done(5000)


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestStartup(TempHome):

    def setUp(self):
        super().setUp()
        # The test home lives in Temp, which check_paths rejects as a home.
        patcher = mock.patch("codeveil.chat.chats._temp_dir",
                             return_value=os.path.join(self.home, "temp"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _run(self, home):
        from codeveil.desktop import app
        from codeveil.i18n import load_language

        err = io.StringIO()
        with mock.patch.dict(os.environ, {"CODEVEIL_HOME": home, "QT_QPA_PLATFORM": "offscreen"}), \
                mock.patch.object(app, "_catalog", lambda: load_language("en")), \
                mock.patch.object(app, "_run_locked", return_value=0) as started, \
                contextlib.redirect_stderr(err):
            code = app.run([])
        return code, err.getvalue(), started

    def test_second_instance_shows_a_message_and_exits(self):
        with InstanceLock(self.home) as lock:
            self.assertTrue(lock.acquire())
            code, err, started = self._run(self.home)
        self.assertEqual(code, 0)
        self.assertIn("already running", err)
        started.assert_not_called()

    def test_first_instance_takes_and_releases_the_lock(self):
        code, _err, started = self._run(self.home)
        self.assertEqual(code, 0)
        started.assert_called_once()
        with InstanceLock(self.home) as lock:
            self.assertTrue(lock.acquire())

    def test_unsafe_home_shows_the_translated_error(self):
        unsafe = os.path.join(self.home, "repo", "home")
        os.makedirs(os.path.join(self.home, "repo", ".git"))
        code, err, started = self._run(unsafe)
        self.assertEqual(code, 1)
        self.assertIn("could not start", err)
        self.assertIn("repository", err)
        started.assert_not_called()

    def test_startup_refresh_failure_is_logged(self):
        gui_app()
        from codeveil.desktop.appstate import AppState
        from codeveil.desktop.bridge.context import AppEvents, BridgeContext
        from codeveil.desktop.bridge.startup import StartupBridge
        from codeveil.desktop.i18n import Translator

        service = mock.Mock()
        service.config_json.side_effect = OSError(SECRET)
        tasks = TaskRunner(pool=QThreadPool(), long_pool=QThreadPool())
        ctx = BridgeContext(service, tasks, AppState(Translator("en")), AppEvents())
        with mock.patch("codeveil.desktop.bridge.startup.log_event") as logged:
            StartupBridge(ctx)
            self.assertTrue(spin_until(lambda: logged.called, 3000))
        self.assertIn(ErrorCode.INTERNAL_ERROR, logged.call_args[0][0])


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class TestSelfTest(unittest.TestCase):

    def test_self_test_loads_the_window(self):
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
        result = subprocess.run(
            [sys.executable, "-m", "codeveil", "--self-test"], cwd=ROOT, env=env,
            capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("self-test: OK", result.stdout)

    def test_self_test_fails_on_qml_errors(self):
        gui_app()
        from codeveil.desktop import app

        broken = tempfile.mkdtemp(prefix="codeveil-qml-")
        self.addCleanup(shutil.rmtree, broken, True)
        with open(os.path.join(broken, "Main.qml"), "w", encoding="utf-8") as handle:
            handle.write("import QtQuick\nItem { width: undefinedName.width }\nsyntax error here\n")
        err, out = io.StringIO(), io.StringIO()
        with mock.patch.object(app, "QML_DIR", app.Path(broken)), \
                contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            code = app.self_test(wait_ms=50)
        self.assertEqual(code, 1)
        self.assertIn("self-test: FAILED", err.getvalue())

    def test_self_test_flag_is_hidden(self):
        from codeveil.__main__ import build_parser

        parser = build_parser()
        self.assertTrue(parser.parse_args(["--self-test"]).self_test)
        self.assertNotIn("self-test", parser.format_help())


if __name__ == "__main__":
    unittest.main()
