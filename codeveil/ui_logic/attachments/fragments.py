"""Fragments (the snippets of a message): service payload, Files tab
groups, pull request pairs, line ranges and saving a snippet."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ... import languages as _languages
from ..messages import Msg, msg
from .common import count_lines, line_segment
from .language_options import all_extensions, detect_variant, language_of_name, valid_variant


def fragments_payload(fragments) -> list:
    """What goes to the service: only the base name, label, code, mode,
    variant and local source of each fragment (fragmentsPayload). The
    whole text and range never travel. The variant is the one the user
    sees ("" generic); a fragment that never got one asks the service to
    detect it ("auto"). The label and the source stay in the chat: the AI
    only gets the code under an alias of the file name."""
    return [{"filename": f.get("filename"), "label": f.get("label") or "",
             "code": f.get("code"), "mode": f.get("mode"),
             "variant": f.get("variant") if f.get("variant") is not None else _languages.AUTO_VARIANT,
             "source": f.get("source") or ""}
            for f in fragments]


# Groups of the Files tab, in their order.
ATTACHMENT_GROUPS = ("snippet", "file", "folder", "pr", "image")
_PR_LABEL_PREFIXES = ("base/", "head/")


def attachment_group(label, source) -> str:
    """Group of a snippet or a sent block in the Files tab: "file" (picked
    from disk), "folder" (from a chosen folder: it keeps a folder label),
    "pr" (a pull request piece: base/ or head/ label, no local source) or
    "snippet" (typed or pasted)."""
    label = str(label or "")
    if source:
        return "folder" if label else "file"
    if label.startswith(_PR_LABEL_PREFIXES):
        return "pr"
    return "snippet"


def pr_pairs(fragments) -> list:
    """How the pull request pieces pair up in the Files tab: one entry per
    snippet, {"pair": key, "side": "base"/"head", "lead": bool, "sides":
    [...]} for a pull request piece (the base and head of one changed file
    share the key folder/name; the first of them leads and shows the pair,
    the other is folded into it) and {"pair": "", "side": "", "lead": True,
    "sides": []} for any other snippet. A renamed file has two names, so
    each side stays on its own."""
    keys = []
    for fragment in fragments:
        label = str(fragment.get("label") or "")
        if attachment_group(label, fragment.get("source")) != "pr":
            keys.append(None)
            continue
        side, _, folder = label.partition("/")
        keys.append((side, folder + "/" + str(fragment.get("filename") or "")))
    sides = {}
    for key in keys:
        if key is not None:
            sides.setdefault(key[1], [])
            if key[0] not in sides[key[1]]:
                sides[key[1]].append(key[0])
    out = []
    seen = set()
    for key in keys:
        if key is None:
            out.append({"pair": "", "side": "", "lead": True, "sides": []})
            continue
        out.append({"pair": key[1], "side": key[0], "lead": key[1] not in seen,
                    "sides": sorted(sides[key[1]], key=("base", "head").index)})
        seen.add(key[1])
    return out


def is_attachment(fragment) -> bool:
    """True if the snippet came from a file and keeps its whole text."""
    return isinstance(fragment.get("full"), str)


def range_text(fragment) -> str:
    """Range for the chip, "120-160", or "" if it is the whole file."""
    if not is_attachment(fragment) or fragment.get("from") is None:
        return ""
    return "%d-%d" % (fragment["from"], fragment["to"])


def chip_detail(fragment) -> dict:
    """Detail of a chip: {"range": "120-160" or "", "lines": Msg range.lines}
    (the UI shows `range (lines)` or just the lines text)."""
    return {"range": range_text(fragment),
            "lines": msg("range.lines", count=count_lines(fragment.get("code") or ""))}


@dataclass(frozen=True)
class RangeResult:
    """Result of parse_range: start/end are None if the range covers the
    whole file; `error` is a Msg when invalid."""

    start: int | None = None
    end: int | None = None
    error: Msg | None = None


def parse_range(from_text, to_text, total: int) -> RangeResult:
    """Validates the "from" and "to" fields (parseRange). Empty = no limit
    on that side. Only digits are accepted."""
    first = str(from_text).strip()
    last = str(to_text).strip()
    digits = re.compile(r"[0-9]+")
    if (first and not digits.fullmatch(first)) or (last and not digits.fullmatch(last)):
        return RangeResult(error=msg("range.integers"))
    start = int(first) if first else 1
    end = int(last) if last else total
    if start < 1 or end > total or start > end:
        return RangeResult(error=msg("range.bounds", total=total))
    if start == 1 and end == total:
        return RangeResult()
    return RangeResult(start, end)


def apply_range(fragment, result: RangeResult) -> None:
    """Sets from/to and recomputes the code of an attached snippet."""
    fragment["from"] = result.start
    fragment["to"] = result.end
    fragment["code"] = line_segment(fragment["full"], result.start, result.end)


def fragment_named(fragments, name, except_fragment=None, label=""):
    """Fragment of the send with that file name and label, case-insensitive.
    The last match wins (fragmentNamed)."""
    found = None
    label = (label or "").lower()
    for fragment in fragments:
        if fragment is not except_fragment and fragment["filename"].lower() == name.lower() \
                and (fragment.get("label") or "").lower() == label:
            found = fragment
    return found


def save_fragment(fragments, name, code, language, entries, editing=None,
                  from_text="", to_text="", variant="", variant_auto=False) -> Msg | None:
    """Create or edit a snippet (saveFragment). Mutates `fragments` /
    `editing` and returns an error Msg, or None when saved.

    `language` is the language entry chosen in the dialog (or None): its
    main extension is appended when the name has none. A name with an
    extension keeps it and that extension decides the language. `variant`
    is the Variant combo value and `variant_auto` is True while the user
    has not chosen it (it was detected); a variant the final language does
    not declare is replaced by detection. A new snippet whose
    file name already exists merges into the existing one (code joined with
    a blank line, and the existing one becomes fixed text: full/from/to are
    dropped; its variant stays).
    """
    extensions = all_extensions(entries)
    name = name.strip()
    if not name:
        return msg("snippet.nameRequired")
    if name.find(".") > 0:
        final = name
    elif language and language["extensions"]:
        final = name + language["extensions"][0]
    else:
        final = name
    entry = language_of_name(final, entries)
    if entry is None:
        return msg("snippet.onlyExtensions", list=", ".join(extensions))
    result = None
    if editing is not None and is_attachment(editing):
        result = parse_range(from_text, to_text, count_lines(editing["full"]))
        if result.error:
            return result.error
    variant = str(variant or "")
    variant_auto = bool(variant_auto)
    if not valid_variant(entry, variant):
        variant = detect_variant(entry, (editing or {}).get("full") or code)
        variant_auto = True
    if editing is not None:
        if fragment_named(fragments, final, editing, editing.get("label")):
            return msg("snippet.duplicateName")
        editing["filename"] = final
        editing["variant"] = variant
        editing["variant_auto"] = variant_auto
        if result is not None:
            apply_range(editing, result)
        else:
            editing["code"] = code
        return None
    existing = fragment_named(fragments, final, None)
    if existing is not None:
        existing["code"] = existing["code"] + "\n\n" + code if existing.get("code") else code
        for key in ("full", "from", "to"):
            existing.pop(key, None)
    else:
        fragments.append({"filename": final, "label": "", "code": code, "mode": "auto",
                          "variant": variant, "variant_auto": variant_auto})
    return None
