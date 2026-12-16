"""Message composer and sending.

Owns what is being written for the open chat: the message text, the
snippet chips (files, ranges, pasted code) with their language variant,
the images (never sent), the model and reasoning selectors, the tokens button,
the review (preview) and the send, plain or live.

Rules come from codeveil.ui_logic (attachments, compose, tokens,
startup); nothing is re-derived here. Every service call and every file
read runs on the task runner (worker threads); results come back on the
GUI thread. Only the base name and the code of each snippet are sent
(`fragments_payload`): paths never leave this module.

Texts for QML are Msg dicts: {"key", "params"} plus an optional
"verbatim" text appended after the translated key (provider errors are
shown verbatim, only their label is translated). A param may itself be
such a dict (translate the inner one first).
"""

from ....ui_logic.errors import error_display
from .bridge import ComposerBridge
from .helpers import local_path, msg_dict, pr_fragments, run_long, scan_files, scan_folder

__all__ = ["ComposerBridge", "error_display", "local_path", "msg_dict", "pr_fragments",
           "run_long", "scan_files", "scan_folder"]
