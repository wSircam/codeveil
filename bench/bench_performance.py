"""Performance benchmark (it does not run in the normal suite).

Usage, from the repo root:  python -m bench.bench_performance [--profile]

Measures obfuscate, check_roundtrip (per file) and restore_code over a
fictional Kotlin corpus of ~30 files / ~350 KB / ~300 symbols.
"""

from __future__ import annotations

import sys
import time

from codeveil.core.obfuscate import Block, InputDoc, obfuscate
from codeveil.core.report import check_roundtrip
from codeveil.core.restore import restore_code
from codeveil.core.textproc import Options

from .corpus import generate


def _timed(function):
    """Runs function and returns (result, seconds)."""
    start = time.perf_counter()
    value = function()
    return value, time.perf_counter() - start


def measure(files=30, target_bytes=350000, symbols=300):
    """Returns a dict with times and sizes."""
    corpus = generate(files, target_bytes, symbols)
    doc = InputDoc(prompt="review findPet", blocks=[Block(n, c) for n, c in corpus])
    result, t_obf = _timed(lambda: obfuscate(doc, Options()))
    mapping = result.mapping

    def roundtrip():
        for original, obf in zip(corpus, result.doc.blocks):
            failure = check_roundtrip(original[1], obf.code, mapping)
            assert failure is None, failure

    _, t_rt = _timed(roundtrip)

    def restore():
        for obf in result.doc.blocks:
            restore_code(obf.code, mapping)

    _, t_rs = _timed(restore)
    return {
        "bytes": sum(len(c) for _, c in corpus),
        "symbols": len(mapping.symbols),
        "obfuscate": t_obf,
        "check_roundtrip": t_rt,
        "restore_code": t_rs,
        "preview_turn_api": _measure_api(corpus),
    }


def _measure_api(corpus) -> float:
    """Time of preview_turn_api with the whole corpus (the Review flow)."""
    import tempfile

    from codeveil.chat.api import preview_turn_api
    from codeveil.chat.chats import ChatStore
    from codeveil.chat.turns import Fragment

    with tempfile.TemporaryDirectory() as home:
        chat = ChatStore(home).create("bench", "review findPet", [])
        fragments = [Fragment(name, code) for name, code in corpus]
        result, seconds = _timed(
            lambda: preview_turn_api(chat, "review findPet", fragments)
        )
        assert result.error is None or result.ok, result.error
        return seconds


def main(arguments) -> None:
    """Prints the times; with --profile it adds the cProfile profile."""
    if "--profile" in arguments:
        import cProfile
        import pstats

        profile = cProfile.Profile()
        profile.enable()
        data = measure()
        profile.disable()
        pstats.Stats(profile).sort_stats("cumulative").print_stats(25)
    else:
        data = measure()
    for key, value in data.items():
        text = ("%.2f s" % value) if isinstance(value, float) else value
        print("%-16s %s" % (key, text))


if __name__ == "__main__":
    main(sys.argv[1:])
