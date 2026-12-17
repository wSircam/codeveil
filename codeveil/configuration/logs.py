"""Local-only diagnostic log: CODEVEIL_HOME/logs/codeveil.log.

The log never leaves the computer and is kept small (rotating file, about
256 KB per file and two backups). It records only what helps to find a bug
without exposing the user's code:

    exception class, error code (AppError) and traceback frames
    (file, line, function)

Exception messages, source lines and local variables are never written:
messages can carry code or names the user wanted to hide.

Until setup_logging(home) runs (tests, the CLI) nothing is written anywhere.
"""

from __future__ import annotations

import logging
import logging.handlers
import os
import traceback
from pathlib import Path
from typing import Optional

from ..errors import AppError

LOGGER_NAME = "codeveil"
LOG_DIR = "logs"
LOG_FILE = "codeveil.log"
MAX_BYTES = 256 * 1024
BACKUP_COUNT = 2
# Chained exceptions followed (raise ... from ...), and frames kept per traceback.
MAX_CHAIN = 5
MAX_FRAMES = 40

logger = logging.getLogger(LOGGER_NAME)
logger.addHandler(logging.NullHandler())
logger.propagate = False

_handler: Optional[logging.Handler] = None


def log_path(home) -> Path:
    return Path(home) / LOG_DIR / LOG_FILE


def setup_logging(home) -> Optional[Path]:
    """Starts writing to CODEVEIL_HOME/logs/codeveil.log. Returns the path,
    or None when the folder cannot be written (logging stays off)."""
    global _handler
    path = log_path(home)
    try:
        os.makedirs(path.parent, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            str(path), maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8")
    except OSError:
        return None
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    stop_logging()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    _handler = handler
    return path


def stop_logging() -> None:
    """Closes the log file (idempotent)."""
    global _handler
    if _handler is not None:
        logger.removeHandler(_handler)
        _handler.close()
        _handler = None


def describe_exception(error: BaseException) -> str:
    """Class, error code and frames of error (and its causes). No message,
    no source lines, no locals."""
    lines = []
    seen = set()
    current: Optional[BaseException] = error
    depth = 0
    while current is not None and id(current) not in seen and depth < MAX_CHAIN:
        seen.add(id(current))
        kind = type(current)
        header = "%s.%s" % (kind.__module__, kind.__qualname__)
        code = getattr(current, "code", None) if isinstance(current, AppError) else None
        if isinstance(code, str):
            header += " code=%s" % code
        lines.append(("caused by " if depth else "") + header)
        frames = traceback.extract_tb(current.__traceback__)[-MAX_FRAMES:]
        for frame in frames:
            lines.append('  File "%s", line %s, in %s' % (frame.filename, frame.lineno, frame.name))
        current = current.__cause__ or current.__context__
        depth += 1
    return "\n".join(lines)


def log_exception(error: BaseException, where: str = "") -> None:
    """Writes the class, code and frames of error to the local log. Never raises."""
    try:
        logger.error("%s%s", ("%s: " % where) if where else "", describe_exception(error))
    except Exception:  # noqa: BLE001 - logging must never break the caller
        pass


def log_event(text: str) -> None:
    """A fixed diagnostic line (never user content). Never raises."""
    try:
        logger.warning("%s", text)
    except Exception:  # noqa: BLE001
        pass
