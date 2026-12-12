# codeveil

[![CI](https://github.com/wSircam/codeveil/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/wSircam/codeveil/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/wSircam/codeveil?include_prereleases&sort=semver)](https://github.com/wSircam/codeveil/releases/latest)
[![Python](https://img.shields.io/badge/python-3.9%2B-blue)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Docs](https://img.shields.io/badge/docs-wsircam.github.io%2Fcodeveil-orange)](https://wsircam.github.io/codeveil/)

**Ask an AI model about your code without showing it your code.**

codeveil runs on your computer. It replaces the sensitive parts of your code (identifiers,
strings, comments and domain terms) with neutral aliases, sends only that veiled version to the
model, and restores the answer back to your real names. The alias map never leaves your machine.

![The Review panel shows the exact text that will be sent and flags possible leaks](docs/assets/screenshots/review-dark.png)

> **Status: early work in progress.** It works end to end for Kotlin, Java, Groovy, Swift and
> Android XML, but expect breaking changes.

## Features

- Round trip: veil before sending, restore the answer, one alias map per chat.
- Public framework and library names stay readable, so the model still understands the code.
- A leak report flags anything that could still reveal your code before you send.
- Desktop app (Qt Quick) for Windows, macOS and Linux. Nothing is served over the network.
- Works with any OpenAI-compatible provider, including local ones such as Ollama. API keys go
  to the system keychain.

## Install

Download the installer for Windows or macOS from
[Releases](https://github.com/wSircam/codeveil/releases), or install from source
(Python 3.9+):

```
pip install ".[desktop]"
codeveil
```

Then add a provider and its API key in **Settings**.
See [Getting started](https://wsircam.github.io/codeveil/getting-started/) for details.

## Documentation

Full docs: **https://wsircam.github.io/codeveil/**

- [How it works](https://wsircam.github.io/codeveil/how-it-works/)
- [Configuration](https://wsircam.github.io/codeveil/configuration/)
- [API keys and security](https://wsircam.github.io/codeveil/api-keys/)
- [Translating the UI](https://wsircam.github.io/codeveil/developers/translating/)
- [Building and releasing](https://wsircam.github.io/codeveil/developers/building/)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Words proposed for the allowlists get a strict review:
anything added there stops being veiled for every user.

## License

[MIT](LICENSE)
