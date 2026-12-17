"""Review of a GitHub pull request (or compare) from its link.

The user pastes a link to a pull request or a compare page. codeveil asks
the GitHub CLI (`gh`, installed and signed in by the user) for the diff and
for the files at both ends, and turns each changed file into at most two
snippets: its base version (before the change) and its head version (after),
each holding only the changed lines with some context around them. The
snippets then go through the normal send, so they are obfuscated like any
other code, and the message asks the AI for a light review (magic numbers,
complexity, error handling...), not for the business logic.

Privacy:
- The link, the owner, the repository, the branch names, the PR title and
  its description are never sent: only the snippets and a fixed message.
- The folders of a file only go into the snippet label, which stays in the
  chat (the AI gets the code under an alias of the file name).
- A file whose language codeveil cannot obfuscate (no lexer for its
  extension) is never sent; it is listed back to the user as skipped.
  Each side of a renamed file is checked under its own name: the old
  content of a file renamed from an unsupported name is never sent.
- File names travel as aliases like any snippet (File1.kt), so a
  sensitive name in a path is not sent. Binary files have no patch and
  are never sent.
"""

from __future__ import annotations

import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from urllib.parse import quote

from .. import languages
from ..errors import AppError, ErrorCode

# https://github.com/<owner>/<repo>/pull/<n>[/files|/commits...]
# https://github.com/<owner>/<repo>/compare/<base>...<head>
_OWNER = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})"
_REPO = r"[A-Za-z0-9._-]{1,100}"
_REF = r"[A-Za-z0-9._/:-]{1,250}"
PULL_RE = re.compile(
    r"^https://github\.com/(%s)/(%s)/pull/([0-9]{1,9})(?:/[A-Za-z]*)?/?(?:[?#]\S*)?$"
    % (_OWNER, _REPO))
COMPARE_RE = re.compile(
    r"^https://github\.com/(%s)/(%s)/compare/(%s?)\.\.\.(%s?)/?(?:[?#]\S*)?$"
    % (_OWNER, _REPO, _REF, _REF))
HUNK_RE = re.compile(r"^@@ -([0-9]+)(?:,([0-9]+))? \+([0-9]+)(?:,([0-9]+))? @@")

# Lines of context added around each changed range.
CONTEXT_LINES = 8
# Size cap of all the snippets of one review (characters).
MAX_TOTAL_CHARS = 80000
GH_TIMEOUT = 60

SIDE_BASE = "base"
SIDE_HEAD = "head"

# Reasons a changed file is not sent.
SKIP_UNSUPPORTED = "unsupported"
SKIP_NO_DIFF = "no_diff"
SKIP_TOO_LARGE = "too_large"
SKIP_UNREADABLE = "unreadable"
SKIP_BINARY = "binary"
# A file the pull request deletes: its old code adds little to a review of
# the changes, costs tokens and sends code that no longer exists.
SKIP_REMOVED = "removed"

# Extensions of files that are binary. GitHub gives no patch for a binary
# file, and also none for an empty one, so the extension tells them apart.
BINARY_EXTENSIONS = frozenset((
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".heic", ".tif", ".tiff",
    ".pdf", ".zip", ".jar", ".aar", ".apk", ".aab", ".ipa", ".so", ".a", ".dylib", ".dll",
    ".exe", ".class", ".dex", ".keystore", ".jks", ".p12", ".ttf", ".otf", ".woff", ".woff2",
    ".mp3", ".mp4", ".wav", ".ogg", ".mov", ".gz", ".tar", ".7z", ".db", ".sqlite", ".realm",
))


class PullRequestError(AppError):
    """The pull request could not be read (never carries gh's output)."""


@dataclass(frozen=True)
class Target:
    """What the link points to."""

    owner: str
    repo: str
    number: int = 0
    base: str = ""
    head: str = ""


@dataclass
class Review:
    """Snippets of a pull request, ready for the composer."""

    # [{filename, label, code}]: base then head of each file, in diff order.
    fragments: list = field(default_factory=list)
    # [{path, reason}] of the changed files that are not sent.
    skipped: list = field(default_factory=list)
    files: int = 0


def parse_link(text: str):
    """Target of a pull request or compare link, or None."""
    text = (text or "").strip()
    match = PULL_RE.match(text)
    if match:
        return Target(match.group(1), match.group(2), number=int(match.group(3)))
    match = COMPARE_RE.match(text)
    if match and match.group(3) and match.group(4):
        return Target(match.group(1), match.group(2), base=match.group(3), head=match.group(4))
    return None


def _no_window() -> dict:
    """subprocess options that keep a console program from opening its own
    console window on Windows (a black window flashing on every gh call
    from the GUI). Empty elsewhere."""
    if sys.platform != "win32":
        return {}
    return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}


# Characters that may stick to a link pasted in a sentence ("see <link>.").
_TRAILING = ".,;:!?)]}>\"'"


def find_link(text: str):
    """(link, rest) for the first pull request or compare link written
    anywhere in the text, with `rest` the text without it (spaces
    collapsed around it); None when there is no such link."""
    text = text or ""
    for match in re.finditer(r"\S+", text):
        token = match.group(0)
        candidate = token.rstrip(_TRAILING)
        if parse_link(candidate) is None:
            continue
        before = text[:match.start()].rstrip()
        after = token[len(candidate):] + text[match.end():]
        after = after.lstrip(_TRAILING).strip() if not after[:1].isspace() else after.strip()
        rest = (before + (" " if before and after else "") + after).strip()
        return candidate, rest
    return None


# Where package managers install gh outside the PATH that a GUI app gets.
# A macOS app opened from Finder or the Dock only has /usr/bin:/bin:/usr/sbin:
# /sbin, so gh from Homebrew or MacPorts was reported as missing although it
# worked in Terminal.
GH_FALLBACK_DIRS = (
    "/opt/homebrew/bin",               # Homebrew on Apple Silicon
    "/usr/local/bin",                  # Homebrew on Intel, the official .pkg
    "/opt/local/bin",                  # MacPorts
    "/home/linuxbrew/.linuxbrew/bin",  # Homebrew on Linux
    "/snap/bin",
    "~/.local/bin",
    "~/bin",
)


def gh_executable() -> str:
    """The gh command to run: "gh" when it is on PATH, else the first gh
    found in GH_FALLBACK_DIRS (not on Windows, where installers set PATH),
    else "gh" (running it then reports gh as missing)."""
    if sys.platform == "win32" or shutil.which("gh") is not None:
        return "gh"
    for folder in GH_FALLBACK_DIRS:
        # POSIX folders only (never reached on Windows).
        candidate = posixpath.join(posixpath.expanduser(folder), "gh")
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return "gh"


def run_gh(args, accept_raw: bool = False) -> str:
    """Runs `gh api ...` and returns its standard output.

    Raises PullRequestError with a stable code; gh's own output is never
    put in the error (it may name private repositories).
    """
    command = [gh_executable(), "api"]
    if accept_raw:
        command += ["-H", "Accept: application/vnd.github.raw"]
    command += list(args)
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=GH_TIMEOUT, check=False, stdin=subprocess.DEVNULL, **_no_window())
    except FileNotFoundError:
        raise PullRequestError(ErrorCode.PR_GH_MISSING, "the GitHub CLI (gh) is not installed",
                               status=409) from None
    except (OSError, subprocess.TimeoutExpired):
        raise PullRequestError(ErrorCode.PR_FETCH_FAILED, "the GitHub CLI did not answer",
                               status=500) from None
    if result.returncode != 0:
        error = (result.stderr or "").lower()
        if "auth login" in error or "not logged" in error or "authentication" in error \
                or "http 401" in error:
            raise PullRequestError(ErrorCode.PR_GH_AUTH, "the GitHub CLI is not signed in",
                                   status=409)
        if "http 404" in error or "not found" in error:
            raise PullRequestError(ErrorCode.PR_NOT_FOUND, "the pull request was not found",
                                   status=404)
        raise PullRequestError(ErrorCode.PR_FETCH_FAILED, "the GitHub CLI failed",
                               status=500)
    return result.stdout


def _json(text: str):
    try:
        return json.loads(text)
    except ValueError:
        raise PullRequestError(ErrorCode.PR_FETCH_FAILED,
                               "the GitHub CLI answered something unexpected",
                               status=500) from None


def hunks(patch: str) -> list:
    """[(base_start, base_count, head_start, head_count)] of a unified diff."""
    found = []
    for line in (patch or "").splitlines():
        match = HUNK_RE.match(line)
        if match:
            found.append((
                int(match.group(1)), int(match.group(2) or 1),
                int(match.group(3)), int(match.group(4) or 1),
            ))
    return found


def line_ranges(spans, total: int, context: int = CONTEXT_LINES) -> list:
    """Merged 1-based inclusive line ranges around (start, count) spans,
    with `context` lines on each side, inside 1..total."""
    ranges = []
    for start, count in spans:
        if total <= 0:
            break
        first = max(1, start - context)
        last = min(total, start + max(count, 1) - 1 + context)
        if first > last:
            continue
        if ranges and first <= ranges[-1][1] + 1:
            ranges[-1] = (ranges[-1][0], max(ranges[-1][1], last))
        else:
            ranges.append((first, last))
    return ranges


def _marker(language, side: str, first: int, last: int) -> str:
    """Comment kept as prose (//@ai, <!--@ai -->) that tells the AI which
    side and lines the next piece is."""
    text = "%s, lines %d-%d" % (side, first, last)
    if language.line_comment and language.line_comment != language.block_comment[0]:
        return language.line_comment + "@ai " + text
    opening, closing = language.block_comment
    return opening + "@ai " + text + " " + closing


def side_snippet(text: str, spans, language, side: str) -> str:
    """The changed ranges of one side of a file, each after its marker."""
    lines = text.splitlines()
    pieces = []
    for first, last in line_ranges(spans, len(lines)):
        pieces.append(_marker(language, side, first, last))
        pieces.extend(lines[first - 1:last])
    return "\n".join(pieces) + ("\n" if pieces else "")


def _contents(target: Target, path: str, ref: str, gh) -> str:
    return gh(["repos/%s/%s/contents/%s?ref=%s" % (
        target.owner, target.repo, quote(path), quote(ref, safe=""))], accept_raw=True)


def _ends(target: Target, gh) -> tuple:
    """(base ref, head ref) to compare."""
    if target.number:
        info = _json(gh(["repos/%s/%s/pulls/%d" % (target.owner, target.repo, target.number)]))
        try:
            return info["base"]["sha"], info["head"]["sha"]
        except (KeyError, TypeError):
            raise PullRequestError(ErrorCode.PR_FETCH_FAILED,
                                   "the GitHub CLI answered something unexpected",
                                   status=500) from None
    return target.base, target.head


def _changed_lines(item: dict) -> int:
    """Lines GitHub counts as changed in a file of a compare (0 if unknown)."""
    def number(key):
        try:
            return max(0, int(item.get(key) or 0))
        except (TypeError, ValueError):
            return 0
    return number("changes") or number("additions") + number("deletions")


def fetch_review(link: str, gh=None) -> Review:
    """Reads the pull request or compare of the link through gh.

    Raises PullRequestError when the link is not a GitHub pull request or
    compare link, or when gh fails, and PR_NO_SUPPORTED_FILES when no
    changed file can be sent.
    """
    gh = gh if gh is not None else run_gh
    target = parse_link(link)
    if target is None:
        raise PullRequestError(ErrorCode.PR_INVALID_LINK, "not a GitHub pull request link")
    base_ref, head_ref = _ends(target, gh)
    compare = _json(gh(["repos/%s/%s/compare/%s...%s" % (
        target.owner, target.repo, quote(base_ref, safe=":"), quote(head_ref, safe=":"))]))
    if not isinstance(compare, dict):
        raise PullRequestError(ErrorCode.PR_FETCH_FAILED,
                               "the GitHub CLI answered something unexpected", status=500)
    merge_base = ((compare.get("merge_base_commit") or {}).get("sha")) or base_ref
    head_sha = head_ref
    review = Review()
    used = 0
    for item in compare.get("files") or []:
        if not isinstance(item, dict) or not item.get("filename"):
            continue
        review.files += 1
        path = str(item["filename"])
        old_path = str(item.get("previous_filename") or path)
        status = str(item.get("status") or "modified")
        name = os.path.basename(path)
        patch = item.get("patch") or ""
        if status == "removed":
            review.skipped.append({"path": path, "reason": SKIP_REMOVED})
            continue
        if not patch and os.path.splitext(name)[1].lower() in BINARY_EXTENSIONS:
            review.skipped.append({"path": path, "reason": SKIP_BINARY})
            continue
        language = languages.by_filename(name)
        if language is None:
            review.skipped.append({"path": path, "reason": SKIP_UNSUPPORTED})
            continue
        found = hunks(patch)
        if not found:
            # GitHub leaves the patch out of a diff too large to show but
            # still counts its lines; an empty file or a pure rename has none.
            reason = SKIP_TOO_LARGE if not patch and _changed_lines(item) else SKIP_NO_DIFF
            review.skipped.append({"path": path, "reason": reason})
            continue
        sides = []
        old_name = os.path.basename(old_path)
        # A renamed file may have changed language: its base side is read
        # with the language of its old name, and is left out (and listed
        # as skipped) when codeveil cannot obfuscate that old name.
        old_language = languages.by_filename(old_name) if old_path != path else language
        with_base = status != "added"
        if with_base and old_language is None:
            with_base = False
            review.skipped.append({"path": old_path, "reason": SKIP_UNSUPPORTED})
        try:
            if with_base:
                text = _contents(target, old_path, merge_base, gh)
                sides.append((SIDE_BASE, old_name, os.path.dirname(old_path),
                              side_snippet(text, [(h[0], h[1]) for h in found], old_language,
                                           SIDE_BASE)))
            if status != "removed":
                text = _contents(target, path, head_sha, gh)
                sides.append((SIDE_HEAD, name, os.path.dirname(path),
                              side_snippet(text, [(h[2], h[3]) for h in found], language,
                                           SIDE_HEAD)))
        except PullRequestError as error:
            if error.code in (ErrorCode.PR_GH_MISSING, ErrorCode.PR_GH_AUTH):
                raise
            review.skipped.append({"path": path, "reason": SKIP_UNREADABLE})
            continue
        size = sum(len(code) for _side, _name, _folder, code in sides)
        if used + size > MAX_TOTAL_CHARS:
            review.skipped.append({"path": path, "reason": SKIP_TOO_LARGE})
            continue
        used += size
        for side, filename, folder, code in sides:
            if code:
                label = side + ("/" + folder if folder else "")
                # The patch GitHub gave stays with both sides: the compare
                # dialog shows it as is (local only, never sent).
                review.fragments.append({"filename": filename, "label": label, "code": code,
                                         "patch": patch})
    if not review.fragments:
        raise PullRequestError(ErrorCode.PR_NO_SUPPORTED_FILES,
                               "no changed file can be reviewed", status=409)
    return review
