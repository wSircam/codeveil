# codeveil

> **Status: early work in progress.** The tool works end to end for Kotlin,
> Swift and Android XML, but the CLI, docs and packaging are still being
> finished. Expect breaking changes. The code and UI are currently in Spanish.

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
- **API mode:** talks to any OpenAI-compatible provider (including local ones
  such as Ollama). API keys never go in the config file.
- **Zero dependencies:** Python standard library only.

## Quick start

```
python -m codeveil              # local page on 127.0.0.1 (--puerto PORT, --abrir to open the browser)
python -m codeveil check-allowlist
python -m unittest discover -s tests -v
```

## Configuration

API mode reads `config.json` from `CODEVEIL_HOME` (default `~/.codeveil`).
It needs at least one provider, and the provider's API key in
`CODEVEIL_HOME/api_key_<name>.txt` or in the `CODEVEIL_API_KEY_<NAME>`
environment variable.

Legacy names from before the rename (`OFUSCADOR_HOME`, `OFUSCADOR_API_KEY_<NAME>`,
`~/.ofuscador`, `~/OfuscadorTrabajo`) are still honored when the new ones are absent.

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

Other keys: `timeout` (seconds, default 120), `port` (default 8765),
`workspace_root`, `ai_root`, `teams`, `view_access`,
`cli_instructions_filename`, `ignore_files`.

## Benchmarks

```
python -m bench.bench_rendimiento    # timings on a fictional corpus
python -m bench.huella               # sha256 fingerprint of the behavior
```

The fingerprint must not change when optimizing: performance work should never
change the output.

## Roadmap

- Complete CLI (obfuscate / restore from the terminal) and a demo.
- Hardening and self-audit of the leak report.
- More languages: the architecture is language-pluggable (see
  `codeveil/lenguajes/`), and contributions for other languages are the main
  long-term goal.
- English UI and docs.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md), especially the rules for proposing new
allowlist words: anything added there stops being veiled for every user, so the
review is strict.

## License

[MIT](LICENSE): free to use, copy, modify and distribute, including in
commercial projects, as long as the copyright notice (credit) is kept.
