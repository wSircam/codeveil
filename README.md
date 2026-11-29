# codeveil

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
- **Local web UI:** a chat-style page served on `127.0.0.1`, with file
  attachments and saved chats.
- **Model providers:** talks to any OpenAI-compatible provider (including local ones
  such as Ollama). API keys never go in the config file.
- **Zero dependencies:** Python standard library only.

## Quick start

Install (Python 3.9 or newer, no dependencies) and run:

```
pip install .
codeveil                        # starts the local page and opens it in your browser
```

Without installing, run it from a checkout:

```
python -m codeveil              # local page on 127.0.0.1 (--port PORT, --no-open to skip opening the browser)
python -m codeveil check-allowlist
python -m unittest discover -s tests -v
```

`python -m codeveil` prints a launch URL such as
`http://127.0.0.1:8765/?t=<secret>`. The browser is opened on that URL
automatically; pass `--no-open` to skip that (servers, CI) and open the printed
URL yourself. Opening that exact URL gives your browser a session cookie and redirects to the page. Opening
`http://127.0.0.1:8765/` without it answers 403, so other local users or
programs cannot load the page or its API token. The secret is new on every
start, so after a restart open the newly printed URL. If the port is busy
the server stops with an error instead of sharing it; pick another one with
`--port`.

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

Either way a console window stays open while codeveil runs and your browser
opens the page; close the window to stop it.

## Configuration

codeveil reads `config.json` from `CODEVEIL_HOME` (default `~/.codeveil`).
It needs at least one provider, and the provider's API key in
`CODEVEIL_HOME/api_key_<name>.txt` or in the `CODEVEIL_API_KEY_<NAME>`
environment variable.

Example `config.json` (every key is optional):

```json
{
  "providers": [
    {"name": "local", "type": "openai", "baseURL": "http://127.0.0.1:11434/v1",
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

Other keys: `timeout` (seconds, default 120), `port` (default 8765),
`ai_root`, `teams`, `view_access`.

## Translating the UI

The web UI ships in English (default) and Spanish. It picks the language saved
in Settings > Appearance, then the browser language, then English.

Each language is one dictionary file in `codeveil/web/i18n/`:

```js
registerLocale("fr", {
  name: "Francais",
  messages: {
    "chat.new": "Nouveau chat",
    "timeline.snippets.one": "{count} snippet",
    "timeline.snippets.other": "{count} snippets"
  }
});
```

To add a language:

1. Copy `codeveil/web/i18n/en.js` to `codeveil/web/i18n/<code>.js`, change the
   code and `name`, and translate every value. Keep the keys and the `{name}`
   placeholders as they are; plural forms use the `.one` / `.other` suffixes.
   `messages` must stay strict JSON (double quotes, no trailing commas) and the
   file must be ASCII (write other characters as `\uXXXX` escapes).
2. Add `"i18n/<code>.js"` to `LOCALE_FILES` in `codeveil/web/server.py`.
3. Add `<script src="/static/i18n/<code>.js"></script>` to
   `codeveil/web/index.html`, next to the other dictionaries.

`python -m pytest tests/test_i18n.py` checks that every dictionary has the same
keys and placeholders as English and a message for every server error code
(`errors.<code>`, see `codeveil/errors.py`). Errors from the AI provider are
always shown verbatim after a translated label.

## Building release binaries

```
pip install pyinstaller
python packaging/build.py       # output in dist/release/ (--skip-installer to skip Inno Setup)
```

On Windows this produces a zip and, if [Inno Setup](https://jrsoftware.org/isinfo.php)
is installed, the installer. macOS builds must be made on a Mac and produce a
`.dmg` for the machine's architecture. Official releases are built by GitHub
Actions when a `vX.Y.Z` tag is pushed (the tag must match `codeveil.VERSION`).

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
