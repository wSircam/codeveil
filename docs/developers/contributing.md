# Contributing

Contributions are welcome, especially support for more languages: the architecture is
language-pluggable (see [File types and languages](file-types.md)).

The full rules live in
[CONTRIBUTING.md](https://github.com/wSircam/codeveil/blob/main/CONTRIBUTING.md). The most
important one: **anything added to an allowlist stops being veiled for every user**, so proposals
need a public documentation link and a strict review. When in doubt, a name is not added.

Tests and fixtures use synthetic code and fictional names only, and no screenshots are committed: never proprietary
code, real private hosts or credentials.

## Development setup

```
pip install -e ".[desktop]" pytest
python -m pytest -q
python -m codeveil check-allowlist   # validates the list and pack format
```

The desktop tests run headless with `QT_QPA_PLATFORM=offscreen`. On Linux they need the Qt system
libraries: `libegl1 libgl1 libxkbcommon0 libfontconfig1 libdbus-1-3`.

Everything in the repository is in English (code, comments, docs and commit messages), except the
Spanish UI dictionary `codeveil/i18n/es.json`. `tests/repo_checks/test_english_only.py` checks it.

## Screenshots

`tools/screenshot_tour.py` renders the app's screens off screen with a fake local provider, so you
can look at UI changes without a real key (keep the output out of the repository):

```
python tools/screenshot_tour.py --out shots --lang en --theme dark
```

## Benchmarks

```
python -m bench.bench_performance    # timings on a fictional corpus
python -m bench.fingerprint          # sha256 fingerprint of the behavior
```

The fingerprint must not change when optimizing: performance work should never change the output.
