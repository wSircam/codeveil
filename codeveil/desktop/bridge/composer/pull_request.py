"""Pull request link in the box: fetching its files, the before/after
pairs and their diffs for the compare window, the per-file preview."""

from __future__ import annotations

from PySide6.QtCore import Slot

from ....chat import pr_review
from ....chat.template import pr_review_request
from ....ui_logic import attachments as att
from ....ui_logic import diff
from ....ui_logic import compose
from ....ui_logic.errors import error_display

from .helpers import msg_dict, pr_fragments
from .signals import ComposerSignals


class PullRequestMixin(ComposerSignals):
    """Part of ComposerBridge (see bridge.py)."""

    def _pr_message(self):
        """(message to send, note, link) while the box holds pull request
        pieces (link: the first pull request link of the box, "" if none):
        the note is the user's own words without any pull request link (the
        link never travels) and the message adds the review request after
        them. None without pull request pieces. The box keeps what the user
        wrote, link included: the request only goes in what is sent (and in
        its own box of the preview)."""
        if not any(att.attachment_group(f.get("label"), f.get("source")) == "pr"
                   for f in self._fragments):
            return None
        note = self._text or ""
        found = pr_review.find_link(note)
        link = found[0] if found else ""
        while found is not None:
            note = found[1]
            found = pr_review.find_link(note)
        note = note.strip()
        request = pr_review_request(self._ui_language() or None)
        return (note + "\n\n" + request if note else request), note, link

    def _pr_link(self):
        """(link, the rest of the message) when the message holds a GitHub
        pull request or compare link to read: nothing else is attached, or
        only the pieces of another pull request (the user pasted a new link
        over the old one: its pieces are replaced). None otherwise
        (pr_review.find_link)."""
        if self._images:
            return None
        found = pr_review.find_link(self._text or "")
        if found is None or not self._fragments:
            return found
        loaded = {str(f.get("pr_link") or "") for f in self._fragments}
        if not all(att.attachment_group(f.get("label"), f.get("source")) == "pr"
                   for f in self._fragments) or "" in loaded:
            return None
        return found if found[0] not in loaded else None

    def _fetch_pr(self, found, then) -> None:
        """Reads the pull request with gh on a worker, then replaces the
        link with the review message and the base/head snippets and runs
        `then` (the send or the review the user asked for). The link itself
        is never sent."""
        service = self._service
        if service is None or self._fetching_pr or self.ctx is None:
            return
        self._error = None
        self._notice = None
        self._pr_skipped = []
        self._fetching_pr = True
        self.stateChanged.emit()
        key = self._chat_key
        request = self._load_request
        language = self._ui_language()
        link = found[0]
        typed = self._text

        def done(result):
            self._fetching_pr = False
            if key != self._chat_key or request != self._load_request or self._text != typed:
                self.stateChanged.emit()
                return
            # The box keeps the user's text and the link: the review request
            # is added to what is sent only (_pr_message). The pieces of a
            # pull request read before (another link) give way to these.
            self._fragments = [f for f in self._fragments
                               if att.attachment_group(f.get("label"), f.get("source")) != "pr"]
            self._fragments.extend(dict(f, pr_link=link)
                                   for f in pr_fragments(result.get("fragments") or []))
            self._refresh_chips()
            skipped = result.get("skipped") or []
            self._pr_skipped = [dict(item, why=msg_dict(item["why"]))
                                for item in compose.pr_skipped_items(skipped)]
            if self._pr_skipped and then == self.send:
                # Some files will not go: never send on the user's behalf
                # then. The Context panel shows which and why; the next Send
                # sends the box as it is (the link is gone, nothing is read
                # again).
                self.stateChanged.emit()
                if self.ctx.app_state is not None:
                    self.ctx.app_state.showContext("files")
                self.skippedAttention.emit()
                return
            then()
            if self._pr_skipped:
                self.skippedAttention.emit()
            self.stateChanged.emit()

        def failed(error):
            self._fetching_pr = False
            self._set_error_from(error)

        self.ctx.tasks.run(lambda: service.pull_request(link, language), done, failed)

    def _pair_indexes(self, index: int) -> list:
        """Indexes of the snippets shown by the Files tab row of `index`:
        both sides of a pull request file (ui_logic.attachments.pr_pairs),
        else just that one."""
        if not 0 <= index < len(self._fragments):
            return []
        pairs = att.pr_pairs(self._fragments)
        key = pairs[index]["pair"]
        if not key:
            return [index]
        return [i for i, pair in enumerate(pairs) if pair["pair"] == key]

    @Slot(str, str, result=int)
    def fileIndex(self, real: str, labels: str) -> int:
        """Index of the pending snippet that a file box of the preview
        stands for (its real name and one of its labels, one per line), so
        the Review tab can open that file's window; -1 when none is."""
        wanted = labels.split("\n") if labels else [""]
        for i, fragment in enumerate(self._fragments):
            if (str(fragment.get("filename") or "") == real
                    and str(fragment.get("label") or "") in wanted):
                return i
        return -1

    @Slot(str, str, result=str)
    def fileGroup(self, real: str, labels: str) -> str:
        """Files tab group of the pending snippet a preview file box
        stands for ("snippet", "file", "folder" or "pr")."""
        index = self.fileIndex(real, labels)
        if index < 0:
            first = (labels.split("\n") or [""])[0]
            return att.attachment_group(first, None)
        fragment = self._fragments[index]
        return att.attachment_group(fragment.get("label"), fragment.get("source"))

    @Slot(int, result="QVariantMap")
    def pairData(self, index: int) -> dict:
        """Both sides of the pull request file of attachment `index`, for
        the compare dialog: {name, base: {code, filename} or None, head:
        ..., patch} with the real code (the //@ai markers say which lines
        each piece is) and the patch GitHub gave ("" for older drafts).
        Any other snippet (typed, a file, a folder piece) comes as its only
        side, head, with plain=True: the dialog then shows its code and how
        it will be sent."""
        out = {"name": "", "base": None, "head": None, "patch": "", "plain": False}
        for i in self._pair_indexes(index):
            fragment = self._fragments[i]
            side, _, folder = str(fragment.get("label") or "").partition("/")
            if side not in ("base", "head"):
                out["name"] = att.display_name(fragment.get("filename"), fragment.get("label"))
                out["head"] = {"code": str(fragment.get("code") or ""),
                               "filename": str(fragment.get("filename") or "")}
                out["plain"] = True
                continue
            out["name"] = (folder + "/" if folder else "") + str(fragment.get("filename") or "")
            out[side] = {"code": str(fragment.get("code") or ""),
                         "filename": str(fragment.get("filename") or "")}
            out["patch"] = out["patch"] or str(fragment.get("patch") or "")
        return out

    @staticmethod
    def _pair_codes(data) -> tuple:
        """(base code, head code, patch) of a pairData dict."""
        data = data if isinstance(data, dict) else {}

        def code(side):
            return str(side.get("code") or "") if isinstance(side, dict) else ""
        return code(data.get("base")), code(data.get("head")), str(data.get("patch") or "")

    @Slot("QVariant", result="QVariantList")
    def pairLines(self, data) -> list:
        """Unified view of a pull request file (pairData): the GitHub patch
        as GitHub shows it, [{kind, text, old, new}]; without a patch (an
        older draft) a diff of the two sent sides."""
        base, head, patch = self._pair_codes(data)
        if patch:
            return diff.patch_lines(patch)
        return [dict(line, old=0, new=0) for line in diff.pair_diff(base, head)]

    @Slot("QVariant", result="QVariantList")
    def pairSplit(self, data) -> list:
        """Side by side view of a pull request file (pairData): rows
        [{left, right}] from the GitHub patch, or from the two sent sides."""
        base, head, patch = self._pair_codes(data)
        return diff.patch_split(patch) if patch else diff.pair_split(base, head)

    @Slot(str, str, result="QVariantList")
    def textLines(self, base: str, head: str) -> list:
        """Unified view of two texts (both sides of a sent pull request
        file, real code): [{kind, text, old, new}] as in pairLines."""
        return [dict(line, old=0, new=0) for line in diff.pair_diff(base, head)]

    @Slot(str, str, result="QVariantList")
    def textSplit(self, base: str, head: str) -> list:
        """Side by side view of two texts (the sides of a changed file as
        they travel, obfuscated): rows [{left, right}] as in pairSplit."""
        return diff.pair_split(base, head)

    @Slot(int)
    def removePair(self, index: int) -> None:
        """Removes every snippet of the Files tab row of `index` (both sides
        of a pull request file)."""
        indexes = self._pair_indexes(index)
        if not indexes:
            return
        self._fragments = [f for i, f in enumerate(self._fragments) if i not in indexes]
        self._refresh_chips()

    @Slot(int)
    def pairPreview(self, index: int) -> None:
        """How attachment `index` will travel (both sides of a pull request
        file, or one snippet):
        the preview of the next send, quietly (the panel stays as it is),
        reduced to that file's boxes; the answer is pairPreviewReady."""
        indexes = self._pair_indexes(index)
        if not indexes or self.ctx is None or self._service is None:
            self.pairPreviewReady.emit(index, {"segments": [], "error": None})
            return
        from ..review import focused_segments
        focus = [[str(self._fragments[i].get("filename") or ""),
                  str(self._fragments[i].get("label") or "")] for i in indexes]
        snapshot = self._snapshot()
        body = self._body(snapshot)
        service = self._service
        chat_id = snapshot["chat_id"]
        if chat_id:
            work = lambda: service.preview(chat_id, body)  # noqa: E731
        else:
            work = lambda: service.draft_preview(body)  # noqa: E731
        key = snapshot["key"]

        def done(result):
            if key != self._chat_key:
                return
            result = dict(result or {})
            self.pairPreviewReady.emit(index, {
                "segments": focused_segments(result, focus),
                "error": error_display(result["error"]) if result.get("error") else None})

        def failed(error):
            if key == self._chat_key:
                self.pairPreviewReady.emit(index, {"segments": [], "error": error_display(error)})

        self.ctx.tasks.run(work, done, failed)
