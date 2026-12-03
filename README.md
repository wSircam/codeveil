# codeveil

[![CI](https://github.com/wSircam/codeveil/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/wSircam/codeveil/actions/workflows/ci.yml)
[![Release](https://github.com/wSircam/codeveil/actions/workflows/release.yml/badge.svg)](https://github.com/wSircam/codeveil/actions/workflows/release.yml)
[![Latest release](https://img.shields.io/github/v/release/wSircam/codeveil?include_prereleases&sort=semver)](https://github.com/wSircam/codeveil/releases/latest)
[![Python](https://img.shields.io/badge/python-3.9%2B-blue)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

> **Status: early work in progress.** The tool works end to end for Kotlin,
> Swift and Android XML, but the CLI, docs and packaging are still being
> finished. Expect breaking changes.

**codeveil** lets you ask an AI model about your code without showing it your
code.

It runs locally, replaces the sensitive parts of a snippet (identifiers,
strings, comments and domain terms) with neutral aliases, sends the veiled
version to the model, and then restores the model's answer back to your
original names using the chat's alias map.

```mermaid
sequenceDiagram
    autonumber
    actor You
    participant CV as codeveil (local)
    participant AI as AI model

    You->>CV: Code snippet with real names
    Note over CV: Veil identifiers, strings,<br/>comments and domain terms<br/>(alias map saved per chat)
    CV->>AI: Neutral code with aliases
    AI-->>CV: Answer using aliases
    Note over CV: Restore aliases<br/>and run the leak report
    CV-->>You: Answer with your real names
```

Your real names never leave your machine: only the veiled version reaches the
model, and the alias map stays local.

## Features

- **Round trip:** obfuscate before sending, restore the answer when it comes
  back, with one alias map per chat.
- **Languages:** Kotlin, Swift and Android XML resources (layouts, strings,
  styles), with view access via `findViewById` and View Binding.
- **Allowlists:** public framework and library names (Android, Java, Kotlin
  stdlib, Apple SDKs) stay readable so the model still understands the code;
  everything else is veiled. Teams can add their own neutral conventions.
- **Leak report:** flags anything that might still reveal the original code.
- **Desktop app:** a chat-style Qt Quick window, with file attachments and
  saved chats. Nothing is served over the network.
- **Model providers:** talks to any OpenAI-compatible provider (including local ones
  such as Ollama). API keys never go in the config file.
- **Small footprint:** the core and the CLI use the Python standard library
  only; the desktop app adds PySide6.

## Quick start

Install with the desktop extra (Python 3.9 or newer; it pulls in PySide6) and run:

```
pip install ".[desktop]"
codeveil                        # opens the desktop app
```

Without installing, run it from a checkout (PySide6 must be installed in that
Python, for example `pip install "PySide6>=6.12"`):

```
python -m codeveil              # opens the desktop app (same as: python -m codeveil desktop)
python -m codeveil check-allowlist
python -m pytest -q             # runs the test suite (pip install pytest)
```

Without PySide6, `python -m codeveil` prints how to install it and exits with
code 2. The core and `check-allowlist` need no dependencies. The tests run with pytest,
like CI (they are plain unittest tests, so `python -m unittest discover -s tests`
also works without installing anything); the desktop tests are skipped when
PySide6 is missing.

## Download / install

No Python or git needed: download a file from the
[Releases](../../releases) page.

- **Windows:** `codeveil-<version>-windows-x64-setup.exe` installs for the
  current user (no admin rights) and adds a Start menu shortcut. A plain
  `codeveil-<version>-windows-x64.zip` with just `codeveil.exe` is also
  available. Windows SmartScreen may warn about an unsigned app: choose
  "More info" > "Run anyway".
- **macOS:** `codeveil-<version>-macos-arm64.dmg` (Apple Silicon) or
  `codeveil-<version>-macos-x86_64.dmg` (Intel). Open it, copy the files to a
  folder and double-click `Start codeveil.command`. The build is unsigned, so
  the first time right-click the file and choose Open, or run
  `xattr -dr com.apple.quarantine <folder>`.

Either way codeveil opens its own window; close it to stop codeveil.

## Configuration

codeveil reads `config.json` from `CODEVEIL_HOME` (default `~/.codeveil`).
It needs at least one provider, and the provider's API key, pasted in
Settings (see [Where your API key is stored](#where-your-api-key-is-stored)).
`config.json` starts with a `_warning` key (restored if removed): edit it through
Settings; hand-editing it is at your own risk.

Example `config.json` (every key is optional):

```json
{
  "providers": [
    {"name": "local", "type": "openai", "baseURL": "http://localhost:11434/v1",
     "models": [{"id": "my-model", "name": "Local", "reasoning": false}]}
  ],
  "default_model": {"provider": "local", "model": "my-model"},
  "chat_archive_after_days": 7,
  "chat_delete_after_archived_days": 30
}
```

Inactive chats are archived after `chat_archive_after_days` days (read only;
unarchive them from the chat's "..." menu) and archived chats are deleted after
`chat_delete_after_archived_days` days.

The first message of a new chat sends one extra request to name the chat. Turn it
off with `"auto_title": false` (or the toggle in Settings > Chats).

Other keys: `timeout` (seconds, default 120), `ai_root`, `teams`,
`view_access`.

### Where your API key is stored

- Keys are entered only in Settings. The `CODEVEIL_API_KEY_<NAME>` environment
  variable is no longer supported.
- Saved keys go to the system keychain through `keyring`: Windows Credential
  Manager, macOS Keychain or the Linux Secret Service. Without a usable keychain
  (for example headless Linux) codeveil falls back to a file under
  `CODEVEIL_HOME/keys` readable only by you (mode 0600), and Settings says so.
  `"key_storage": "file"` in `config.json` forces the file.
- `CODEVEIL_HOME/keys.json` holds no secrets: it records which provider type and
  base URL each key belongs to. If that target changes (by hand or in Settings),
  codeveil does not send the key until you choose Keep or Clear in Settings.
- `CODEVEIL_HOME` holds your chats, which contain real code. When codeveil creates
  it, it is restricted to your user; an existing folder readable by others gets a
  warning at startup, and a home inside the Temp folder is rejected. Keep it in
  your user profile, not on a shared drive or in a repo.
- Moving `CODEVEIL_HOME` to another machine: paste the keys again.
- macOS: until the app is signed, each new build asks again for Keychain access;
  allow it.

**Trust boundary.** This protects your key against other accounts on the
computer and against copies of the disk, backups or zipped homes (as long as the
keychain is used; a file fallback copied with the disk exposes the key). It does
not protect against malware or other programs running as your user, or against
administrators. Hand-editing `config.json` or `keys.json` is an accepted risk:
it can break the app or send your key to another host.

## Translating the UI

The UI ships in English (default) and Spanish. It picks the language saved
in Settings > Appearance, then the system language, then English.

Each language is one JSON file in `codeveil/i18n/`, shared by every front end:

```json
{
  "name": "Francais",
  "messages": {
    "chat.new": "Nouveau chat",
    "timeline.snippets.one": "{count} snippet",
    "timeline.snippets.other": "{count} snippets"
  }
}
```

To add a language, copy `codeveil/i18n/en.json` to `codeveil/i18n/<code>.json`,
change the `name` and translate every value. Keep the keys and the `{name}`
placeholders as they are; plural forms use the `.one` / `.other` suffixes. The
file must be ASCII (write other characters as `\uXXXX` escapes). The app
picks the new file up by itself: no other file needs to change.

`python -m pytest tests/test_i18n.py` checks that every dictionary has the same
keys and placeholders as English and a message for every error code
(`errors.<code>`, see `codeveil/errors.py`). Errors from the AI provider are
always shown verbatim after a translated label.

## Building the desktop app

The desktop app is frozen with [PyInstaller](https://pyinstaller.org) as a one-folder
build (`packaging/codeveil.spec`) that bundles the QML files, the translations, the
templates and the data lists.

```
pip install ".[desktop]" pyinstaller
python packaging/build.py       # output in dist/release/ (--skip-installer to skip Inno Setup)
```

The raw build is `dist/codeveil/`: `codeveil` is the windowed launcher and
`codeveil-cli` is the same program with a console (`codeveil-cli --version`).
On Windows the script also produces a zip and, if
[Inno Setup](https://jrsoftware.org/isinfo.php) is installed, an installer. macOS
builds must be made on a Mac and produce a `.dmg` with `codeveil.app` for the
machine's architecture; Linux gets a `.tar.gz`.

CI (`.github/workflows/ci.yml`) runs the tests on Windows, Linux and macOS. Release
builds (`release.yml`) run when a `vX.Y.Z` tag is pushed (the tag must match
`codeveil.VERSION`) or manually. The binaries are not code-signed yet: the signing
steps are marked placeholders in `release.yml`, `packaging/codeveil.spec` and
`packaging/windows/codeveil.iss`.

### Release checklist

- On Windows, macOS and a desktop Linux session, the bundled
  `codeveil-cli --self-test` must report a real keychain backend
  (`keychain: <backend>`), not `keychain: none, file fallback`.

## Benchmarks

```
python -m bench.bench_performance    # timings on a fictional corpus
python -m bench.fingerprint               # sha256 fingerprint of the behavior
```

The fingerprint must not change when optimizing: performance work should never
change the output.

## Roadmap

- Complete CLI (obfuscate / restore from the terminal) and a demo.
- Hardening and self-audit of the leak report.
- More languages: the architecture is language-pluggable (see
  `codeveil/languages/`), and contributions for other languages are the main
  long-term goal.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md), especially the rules for proposing new
allowlist words: anything added there stops being veiled for every user, so the
review is strict.

## License

[MIT](LICENSE): free to use, copy, modify and distribute, including in
commercial projects, as long as the copyright notice (credit) is kept.
