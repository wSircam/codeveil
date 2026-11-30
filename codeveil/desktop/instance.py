"""Single instance per CODEVEIL_HOME: an OS-level exclusive lock on
CODEVEIL_HOME/codeveil.lock.

The lock is held through an open file handle (fcntl.flock on POSIX,
msvcrt.locking on Windows), so the operating system releases it when the
process ends, even after a crash: a leftover lock file is never stale.
The file itself is not deleted on release (deleting it would race with a
second instance opening it).

Pure Python: no Qt needed.
"""

from __future__ import annotations

import os
from pathlib import Path

LOCK_FILE = "codeveil.lock"


class InstanceLock:
    """lock = InstanceLock(home); lock.acquire() -> True when this process
    is the only instance; lock.release() when it exits."""

    def __init__(self, home):
        self.path = Path(home) / LOCK_FILE
        self._handle = None

    @property
    def held(self) -> bool:
        return self._handle is not None

    def acquire(self) -> bool:
        """True when the lock is now held by this object. False when another
        instance holds it. OSError when the folder cannot be written."""
        if self._handle is not None:
            return True
        os.makedirs(self.path.parent, exist_ok=True)
        handle = open(self.path, "a+b")
        try:
            _lock(handle)
        except OSError:
            handle.close()
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        """Releases the lock (idempotent)."""
        handle, self._handle = self._handle, None
        if handle is None:
            return
        try:
            _unlock(handle)
        except OSError:
            pass
        finally:
            handle.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.release()


if os.name == "nt":
    import msvcrt

    def _lock(handle) -> None:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)

    def _unlock(handle) -> None:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _lock(handle) -> None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(handle) -> None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
