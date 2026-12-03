"""sha256 fingerprint of the behavior of obfuscate and restore (not a test).

Usage, from the repo root:  python -m bench.fingerprint

Runs obfuscate, check_roundtrip, restore_code, restore_prose,
restore_filename and the API mode preview over the tests/fixtures files
and over ~300 random inputs with a fixed seed (several blocks, Kotlin
and Swift, deliberately mutated aliases). It prints one sha256 per
section and a total one: an optimization that does not change the
behavior leaves the fingerprint intact. All the names are fictional.

Leak findings are keyed with a random per-process HMAC key in production
(core/report.py); the bench pins that key in this process only, so the
fingerprint is the same on every run.
"""

from __future__ import annotations

import dataclasses
import glob
import hashlib
import json
import os
import random
import re
import tempfile

from codeveil import languages
from codeveil.chat.api import preview_turn_api
from codeveil.chat.chats import ChatStore
from codeveil.chat.turns import Fragment
from codeveil.core.mapping import Mapping
from codeveil.core.obfuscate import Block, InputDoc, obfuscate
from codeveil.core import report as _report
from codeveil.core.report import check_roundtrip
from codeveil.core.restore import restore_code, restore_filename, restore_prose
from codeveil.core.textproc import Options, Report, transform_prose

# Fixed finding key for this bench process only (production keeps its
# random per-process key): finding ids become reproducible across runs.
BENCH_FINDING_KEY = b"codeveil-bench-fingerprint-key-0"

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "..", "tests", "fixtures")
ALIAS_RE = re.compile(r"\b(?:Cls|fn|prop|pkg|File)\d+\b|\b(?:CONST|STR|TERM)_\d+\b")

SYLLABLES = ("ma", "to", "ri", "ca", "ve", "lu", "pa", "no", "se", "di", "fa", "gu")
LIBRARY = ("println", "String", "Int", "List", "map", "filter", "let", "x", "i", "it")
ALIAS_PREFIXES = ("Cls", "fn", "prop", "CONST_", "STR_", "TERM_", "pkg", "File")


def _flat(value):
    """Converts dataclasses and result objects to comparable data."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {k: _flat(v) for k, v in dataclasses.asdict(value).items()}
    if isinstance(value, dict):
        return {str(k): _flat(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_flat(v) for v in value]
    return value


class Accumulator:
    """Incremental hash of a section."""

    def __init__(self):
        self.hash = hashlib.sha256()
        self.items = 0

    def add(self, label, value):
        data = json.dumps([label, _flat(value)], sort_keys=True, ensure_ascii=True,
                          default=str)
        self.hash.update(data.encode("ascii"))
        self.items += 1

    def hex(self):
        return self.hash.hexdigest()


def _stable_map(mapping) -> dict:
    """Map without the creation date."""
    data = json.loads(mapping.to_json())
    data.pop("created", None)
    return data


def _name(rng, capital) -> str:
    """Fictional name made of syllables, sometimes with digits."""
    text = "".join(rng.choice(SYLLABLES) for _ in range(rng.randint(2, 4)))
    if rng.random() < 0.15:
        text += str(rng.randint(1, 12))
    if rng.random() < 0.15:
        text += rng.choice(SYLLABLES).upper() + rng.choice(SYLLABLES)
    return text.capitalize() if capital else text


def _vocab(rng):
    """Name vocabulary of an input; some with an alias shape."""
    classes = [_name(rng, True) for _ in range(rng.randint(2, 8))]
    members = [_name(rng, False) for _ in range(rng.randint(3, 12))]
    if rng.random() < 0.3:
        members.append("fn%d" % rng.randint(1, 15))
    if rng.random() < 0.2:
        classes.append("Cls%d" % rng.randint(1, 15))
    if rng.random() < 0.2:
        members.append("NEW_" + _name(rng, False))
    return classes, members


def _kotlin_line(rng, classes, members) -> str:
    c, m, n = rng.choice(classes), rng.choice(members), rng.choice(members)
    lib = rng.choice(LIBRARY)
    options = (
        "val %s = %s(%s).%s()" % (n, c, m, lib),
        'println("text %s %d")' % (m, rng.randint(0, 99)),
        'val %s = "%s ${%s}"' % (n, m, n),
        "fun %s(%s: %s): %s { return %s.%s }" % (m, n, c, c, n, lib),
        "// comment about %s" % m,
        "//@ai request about %s and %s" % (m, c),
        "/* block %s */ val `%s %s` = 1" % (n, n, m),
        "class %s(val %s: Int) { fun %s() = %s }" % (c, m, n, m),
        "const val %s_%s = %d" % (m.upper(), n.upper(), rng.randint(0, 9)),
    )
    return rng.choice(options)


def _swift_line(rng, classes, members) -> str:
    c, m, n = rng.choice(classes), rng.choice(members), rng.choice(members)
    options = (
        "let %s = %s(%s: 1)" % (n, c, m),
        'print("text \\(%s) %s")' % (m, n),
        "func %s(%s: %s) -> %s { return %s }" % (m, n, c, c, n),
        "// comment %s" % m,
        "struct %s { var %s: Int; let %s = 2 }" % (c, m, n),
        "enum %s { case %s, %s }" % (c, m, n),
    )
    return rng.choice(options)


def _code(rng, swift, classes, members) -> str:
    """A code block with several lines."""
    lines = []
    for _ in range(rng.randint(3, 25)):
        make = _swift_line if swift else _kotlin_line
        lines.append("    " * rng.randint(0, 2) + make(rng, classes, members))
    header = "package com.demo.mod%d\n\n" % rng.randint(1, 3) if not swift else "import Foundation\n\n"
    return header + "\n".join(lines) + "\n"


def _input(rng):
    """Random (InputDoc, is_swift)."""
    swift = rng.random() < 0.3
    classes, members = _vocab(rng)
    blocks = []
    for index in range(rng.randint(1, 4)):
        stem = rng.choice(classes) if rng.random() < 0.8 else "file %d" % index
        if rng.random() < 0.1:
            stem = "x"
        blocks.append(Block("%s.%s" % (stem, "swift" if swift else "kt"),
                            _code(rng, swift, classes, members)))
    words = classes + members + ["hello", "review", "the", "code", "of"]
    prompt = " ".join("`%s`" % rng.choice(words) if rng.random() < 0.3
                      else rng.choice(words) for _ in range(rng.randint(3, 15)))
    terms = [_name(rng, True) + "corp"] if rng.random() < 0.3 else []
    if terms:
        prompt += " " + terms[0].lower()
    return InputDoc(prompt=prompt, blocks=blocks, terms=terms), swift


def _mutate_token(rng, alias) -> str:
    """A malicious or accidental variant of an alias."""
    kind = rng.randint(0, 9)
    if kind == 0:
        return alias + "Impl"
    if kind == 1:
        return "my" + alias
    if kind == 2:
        return alias + "x"
    if kind == 3:
        return alias.lower()
    if kind == 4:
        return alias.upper()
    if kind == 5:
        return alias + "7"
    if kind == 6:
        return "`%s`" % alias
    if kind == 7:
        return "NEW_%s" % alias
    if kind == 8:
        return "%s_%s" % (alias, rng.choice(("a", "B", "9")))
    return rng.choice(ALIAS_PREFIXES) + str(rng.randint(1, 400))


def _mutate_text(rng, text) -> str:
    """Mutates some aliases of the obfuscated text."""
    def repl(match):
        if rng.random() < 0.35:
            return _mutate_token(rng, match.group(0))
        return match.group(0)
    result = ALIAS_RE.sub(repl, text)
    if rng.random() < 0.5:
        result += "\n// rest unchanged\nfoo(...)\n" + rng.choice(("fn1x", "Cls2Impl", "STR_1", "NEW_zz"))
    return result


def _restore_all(acc, label, text, mapping, language, original=None):
    """Records restore_code, restore_prose and check_roundtrip of a text."""
    acc.add(label + ".code", restore_code(text, mapping, language))
    acc.add(label + ".prose", restore_prose(text, mapping))
    if original is not None:
        acc.add(label + ".rt", check_roundtrip(original, text, mapping, language))


def _process_doc(acc, label, doc, rng, mapping=None):
    """obfuscate + normal and mutated restorations of a document."""
    mapping = mapping if mapping is not None else Mapping()
    result = obfuscate(doc, Options(), mapping=mapping)
    acc.add(label + ".obf", {
        "prompt": result.doc.prompt,
        "blocks": [(b.filename, b.code) for b in result.doc.blocks],
        "report": result.report,
        "map": _stable_map(mapping),
    })
    valid = [b for b in doc.blocks if languages.by_filename(b.filename)]
    for index, (orig, obf) in enumerate(zip(valid, result.doc.blocks)):
        language = languages.for_file(orig.filename)
        _restore_all(acc, "%s.b%d" % (label, index), obf.code, mapping,
                     language, orig.code)
        mutated = _mutate_text(rng, obf.code)
        _restore_all(acc, "%s.m%d" % (label, index), mutated, mapping,
                     language, orig.code)
        acc.add("%s.fn%d" % (label, index), restore_filename(obf.filename, mapping, []))
        acc.add("%s.fm%d" % (label, index),
                restore_filename(_mutate_text(rng, obf.filename), mapping, []))
    # The prompt is restored with the Kotlin lexer, as before there was no
    # default language (test data).
    kotlin = languages.by_id("kotlin")
    _restore_all(acc, label + ".prompt", result.doc.prompt, mapping, kotlin)
    _restore_all(acc, label + ".pmut", _mutate_text(rng, result.doc.prompt),
                 mapping, kotlin)
    acc.add(label + ".tp", _prose(rng, mapping, doc))
    return mapping


def _prose(rng, mapping, doc):
    """transform_prose directly with the default allowlist."""
    from codeveil.core.allowlist import Allowlist

    # The Kotlin lists, as before there was no default language (test data).
    allowlist = Allowlist.load_default(terms=tuple(doc.terms), active_units=("kotlin",))
    report = Report()
    output = transform_prose(doc.prompt + "\r\n`something odd` \u00f1u fn1(", mapping,
                             allowlist, Options(), report)
    return {"text": output, "report": report}


def fixtures_section():
    acc = Accumulator()
    for path in sorted(glob.glob(os.path.join(FIXTURES, "*"))):
        # Only loose files: the subfolders (fixtures/android) do not take
        # part, so the Kotlin and Swift fingerprint does not change.
        if not os.path.isfile(path):
            continue
        name = os.path.basename(path)
        with open(path, encoding="utf-8") as handle:
            code = handle.read()
        doc = InputDoc(prompt="review `%s` and the class" % name.split(".")[0],
                       blocks=[Block(name, code)], terms=[])
        _process_doc(acc, name, doc, random.Random(name))
    return acc


def random_section(count=300, seed=20240601):
    acc = Accumulator()
    for number in range(count):
        rng = random.Random(seed + number)
        doc, _ = _input(rng)
        mapping = _process_doc(acc, "r%d" % number, doc, rng)
        # Second send with the same map (alias continuity).
        doc2, _ = _input(rng)
        _process_doc(acc, "r%d.s" % number, doc2, rng, mapping=mapping)
    return acc


def api_section():
    """API mode preview with several files."""
    acc = Accumulator()
    for number in range(12):
        rng = random.Random(777 + number)
        doc, _ = _input(rng)
        with tempfile.TemporaryDirectory() as home:
            chat = ChatStore(home).create("t", "goal " + doc.prompt, list(doc.terms))
            fragments = [Fragment(b.filename, b.code) for b in doc.blocks]
            try:
                res = preview_turn_api(chat, doc.prompt, fragments)
            except Exception as error:  # the type and message count too
                acc.add("api%d" % number, ["exception", type(error).__name__, str(error)])
                continue
            acc.add("api%d" % number, {
                "ok": res.ok, "error": res.error, "text": res.text, "report": res.report,
            })
    return acc


def main() -> None:
    _report._FINDING_KEY = BENCH_FINDING_KEY
    sections = (
        ("fixtures", fixtures_section),
        ("random", random_section),
        ("api", api_section),
    )
    total = hashlib.sha256()
    for name, function in sections:
        acc = function()
        print("%-10s %6d items  %s" % (name, acc.items, acc.hex()))
        total.update(acc.hex().encode("ascii"))
    print("TOTAL      %s" % total.hexdigest())


if __name__ == "__main__":
    main()
