"""Runs blocking calls on a QThreadPool and reports back on the GUI thread.

    runner.run(fn, on_ok, on_error)

fn runs on a worker thread. on_ok(result) or on_error(error) is then called
on the thread the runner lives in (the GUI thread), never on the worker.
Worker threads never touch QML objects: they only emit one signal that is
delivered through a queued connection.

Errors have one shape, matching codeveil.errors:

    {"code": str, "message": str, "params": dict}

AppError keeps its code and message; the AI provider message stays verbatim.
Anything else becomes the code internal_error.

For live output (streaming) pass on_event: fn then receives the keyword
argument on_event, a callable on_event(kind, data) that is safe to call from
the worker; each call is delivered to the on_event callback on the GUI thread.

Two pools: short tasks (reads, saves, previews) run on the global pool;
run(..., long=True) puts provider-bound work (a send that waits for the
whole answer) on a separate, bounded pool so a few slow sends never starve
the short tasks. Every worker exception is written to the local log
(codeveil.configuration.logs: class, code and frames only).

At shutdown call shutdown() first (callbacks are dropped, nothing reaches a
dead bridge), then wait_for_done(timeout) for both pools.
"""

from __future__ import annotations

import itertools
import time

from PySide6.QtCore import QObject, QRunnable, Qt, QThread, QThreadPool, Signal, Slot

from ...errors import AppError, ErrorCode
from ...configuration.logs import log_exception

# Threads of the dedicated pool for long provider-bound tasks.
LONG_POOL_THREADS = 4
# Minimum threads of the global pool for short tasks.
SHORT_POOL_MIN_THREADS = 4

_long_pool = None


def short_pool() -> QThreadPool:
    """The global pool, with at least SHORT_POOL_MIN_THREADS threads."""
    pool = QThreadPool.globalInstance()
    wanted = max(SHORT_POOL_MIN_THREADS, QThread.idealThreadCount())
    if pool.maxThreadCount() < wanted:
        pool.setMaxThreadCount(wanted)
    return pool


def long_task_pool() -> QThreadPool:
    """Process-wide pool for long provider-bound tasks (bounded)."""
    global _long_pool
    if _long_pool is None:
        _long_pool = QThreadPool()
        _long_pool.setMaxThreadCount(LONG_POOL_THREADS)
    return _long_pool


def error_dict(error: BaseException) -> dict:
    """Uniform {"code", "message", "params"} for any exception."""
    if isinstance(error, AppError):
        params = dict(error.params) if error.params else {}
        status = getattr(error, "provider_status", None)
        if error.code == ErrorCode.PROVIDER_ERROR and status is not None:
            params["status"] = status
        return {"code": error.code, "message": error.message, "params": params}
    return {
        "code": ErrorCode.INTERNAL_ERROR,
        "message": "unexpected internal error",
        "params": {"type": type(error).__name__},
    }


class _Job(QRunnable):
    def __init__(self, runner, task_id, fn, wants_events):
        super().__init__()
        self._runner = runner
        self._task_id = task_id
        self._fn = fn
        self._wants_events = wants_events

    def run(self) -> None:
        runner, task_id = self._runner, self._task_id
        try:
            if self._wants_events:
                def on_event(kind, data=None):
                    _emit(runner._event, task_id, kind, data)

                result = self._fn(on_event=on_event)
            else:
                result = self._fn()
        except BaseException as error:  # noqa: BLE001 - reported, never raised
            log_exception(error, "task failed")
            _emit(runner._done, task_id, False, error_dict(error))
        else:
            _emit(runner._done, task_id, True, result)
        finally:
            self._fn = None


def _emit(signal, *args) -> None:
    """Emits from a worker; the runner may already be deleted at shutdown
    (RuntimeError from the dead C++ object): the result is then dropped."""
    try:
        signal.emit(*args)
    except RuntimeError:
        pass


class TaskRunner(QObject):
    """Thread-pool helper. Create it on the GUI thread."""

    # (task id, result) and (task id, error dict): the same results as the
    # callbacks, for code that prefers signals.
    finished = Signal(int, object)
    failed = Signal(int, object)

    _done = Signal(int, bool, object)
    _event = Signal(int, str, object)

    def __init__(self, parent=None, pool=None, long_pool=None):
        super().__init__(parent)
        self._pool = pool or short_pool()
        self._long_pool = long_pool or long_task_pool()
        self._ids = itertools.count(1)
        self._callbacks = {}
        self._closed = False
        self._done.connect(self._deliver_done, Qt.ConnectionType.QueuedConnection)
        self._event.connect(self._deliver_event, Qt.ConnectionType.QueuedConnection)

    def run(self, fn, on_ok=None, on_error=None, on_event=None, *, long: bool = False) -> int:
        """Starts fn on a pool and returns the task id. long=True: fn waits
        on the AI provider (a send), so it runs on the dedicated long pool.
        After shutdown() fn still runs (a last save must not be lost) but
        its callbacks are never called."""
        task_id = next(self._ids)
        if not self._closed:
            self._callbacks[task_id] = (on_ok, on_error, on_event)
        pool = self._long_pool if long else self._pool
        pool.start(_Job(self, task_id, fn, on_event is not None))
        return task_id

    def shutdown(self) -> None:
        """Stops delivering results: pending callbacks are dropped so no
        bridge is called while (or after) the app tears down."""
        self._closed = True
        self._callbacks.clear()

    @Slot(int, bool, object)
    def _deliver_done(self, task_id, ok, payload) -> None:
        if self._closed:
            return
        on_ok, on_error, _on_event = self._callbacks.pop(task_id, (None, None, None))
        if ok:
            if on_ok is not None:
                on_ok(payload)
            self.finished.emit(task_id, payload)
        else:
            if on_error is not None:
                on_error(payload)
            self.failed.emit(task_id, payload)

    @Slot(int, str, object)
    def _deliver_event(self, task_id, kind, data) -> None:
        if self._closed:
            return
        callbacks = self._callbacks.get(task_id)
        if callbacks is not None and callbacks[2] is not None:
            callbacks[2](kind, data)

    def wait_for_done(self, timeout_ms: int = -1) -> bool:
        """Blocks until both pools are idle or timeout_ms passes (-1: no
        limit; shutdown and tests). True when both are idle."""
        if timeout_ms < 0:
            short_idle = self._pool.waitForDone(-1)
            return self._long_pool.waitForDone(-1) and short_idle
        deadline = time.monotonic() + timeout_ms / 1000.0
        short_idle = self._pool.waitForDone(timeout_ms)
        left = max(0, int((deadline - time.monotonic()) * 1000))
        return self._long_pool.waitForDone(left) and short_idle
