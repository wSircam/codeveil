# codeveil

**Ask an AI model about your code without showing it your code.**

!!! warning "Early work in progress"
    The tool works end to end, but the CLI, docs and packaging are still being finished.
    Expect breaking changes.

codeveil runs on your computer. Before a message goes to the model it replaces the sensitive parts
of your code (identifiers, strings, comments and domain terms) with neutral aliases, sends that
veiled version, and then restores the model's answer back to your real names using the chat's
alias map.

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

Your real names never leave your machine: only the veiled version reaches the model, and the alias
map stays local.

![The Review panel shows the exact text that will be sent and flags possible leaks](assets/screenshots/review-dark.png)

## Features

- **Round trip:** obfuscate before sending, restore the answer when it comes back, with one alias
  map per chat.
- **Languages:** Kotlin, Java, Groovy, Swift and XML, with Android resources (layouts, strings,
  styles) and view access through `findViewById` and View Binding. See
  [File types and languages](developers/file-types.md).
- **Allowlists:** public framework and library names stay readable so the model still understands
  the code; everything else is veiled.
- **Leak report:** flags anything that might still reveal the original code, before you send.
- **Desktop app:** a chat-style Qt Quick window with file attachments, saved chats and a review
  panel. Nothing is served over the network.
- **Any OpenAI-compatible provider,** including local ones such as Ollama. API keys go to the system
  keychain, never to the config file.
- **Small footprint:** the core uses the Python standard library only; the desktop app adds
  PySide6.

## Next steps

- [Getting started](getting-started.md): download or install and send your first message.
- [How it works](how-it-works.md): aliases, allowlists and the leak report.
- [API keys and security](api-keys.md): where keys and chats are stored, and what codeveil does and
  does not protect against.
