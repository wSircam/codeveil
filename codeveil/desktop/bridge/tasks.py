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
"""

from __future__ import annotations

import itertools

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal, Slot

from ...errors import AppError, ErrorCode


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
                    runner._event.emit(task_id, kind, data)

                result = self._fn(on_event=on_event)
            else:
                result = self._fn()
        except BaseException as error:  # noqa: BLE001 - reported, never raised
            runner._done.emit(task_id, False, error_dict(error))
        else:
            runner._done.emit(task_id, True, result)


class TaskRunner(QObject):
    """Thread-pool helper. Create it on the GUI thread."""

    # (task id, result) and (task id, error dict): the same results as the
    # callbacks, for code that prefers signals.
    finished = Signal(int, object)
    failed = Signal(int, object)

    _done = Signal(int, bool, object)
    _event = Signal(int, str, object)

    def __init__(self, parent=None, pool=None):
        super().__init__(parent)
        self._pool = pool or QThreadPool.globalInstance()
        self._ids = itertools.count(1)
        self._callbacks = {}
        self._done.connect(self._deliver_done, Qt.ConnectionType.QueuedConnection)
        self._event.connect(self._deliver_event, Qt.ConnectionType.QueuedConnection)

    def run(self, fn, on_ok=None, on_error=None, on_event=None) -> int:
        """Starts fn on the pool and returns the task id."""
        task_id = next(self._ids)
        self._callbacks[task_id] = (on_ok, on_error, on_event)
        self._pool.start(_Job(self, task_id, fn, on_event is not None))
        return task_id

    @Slot(int, bool, object)
    def _deliver_done(self, task_id, ok, payload) -> None:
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
        callbacks = self._callbacks.get(task_id)
        if callbacks is not None and callbacks[2] is not None:
            callbacks[2](kind, data)

    def wait_for_done(self, timeout_ms: int = -1) -> bool:
        """Blocks until the pool is idle (shutdown and tests)."""
        return self._pool.waitForDone(timeout_ms)
