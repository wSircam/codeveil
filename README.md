# codeveil

[![CI](https://github.com/wSircam/codeveil/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/wSircam/codeveil/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.12%2B-blue)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Docs](https://img.shields.io/badge/docs-wsircam.github.io%2Fcodeveil-orange)](https://wsircam.github.io/codeveil/)

**Ask an AI model about your code without showing it your code.**

codeveil is a desktop chat for AI models that runs on your computer. Before anything is sent, it
replaces the names, strings and comments in your code with neutral aliases. The model answers in
aliases, and codeveil restores the answer to your real names. The alias map never leaves your
machine.

> **Early work in progress.** It works end to end for Kotlin, Java, Groovy, Swift and Android
> XML. Expect breaking changes before 1.0.

## A real round trip

This Kotlin file has a bug: `||` should be `&&`.

```kotlin
class LoyaltyCalculator(private val ledger: PointsLedger) {
    // Gold members earn double points, but only on orders over 50 euros
    fun awardPoints(order: Order, member: Member) {
        val base = (order.totalCents / 100).toInt()
        val points = if (member.tier == "GOLD" || order.totalCents > 5_000) base * 2 else base
        ledger.add(member.id, points, reason = "order ${order.id}")
    }
}
```

You ask: *"Customers outside the top tier are getting the doubled reward on large orders. Only
top-tier customers should get it, and only on large orders. Find the bug and return the fixed
function."* The model receives the code as `Cls1.kt`:

```kotlin
class Cls1(private val prop1: Cls2) {
    fun fn1(prop2: Cls3, prop3: Cls4) {
        val prop4 = (prop2.prop5 / 100).toInt()
        val prop6 = if (prop3.prop7 == "STR_1" || prop2.prop5 > 5_000) prop4 * 2 else prop4
        prop1.add(prop3.id, prop6, prop8 = "STR_2")
    }
}
```

The names, both strings and the comment are gone. Language and library names (`toInt`, `add`)
stay, so the model can still reason about the code. GLM-5.3-Flash answered in aliases (excerpt):

```text
The bug is in the condition that grants the doubled reward: it uses `||` instead of `&&`.

        val prop6 = if (prop3.prop7 == "STR_1" && prop2.prop5 > 5_000) prop4 * 2 else prop4

- `prop3.prop7 == "STR_1"` checks if the customer is top-tier.
```

codeveil restored the answer on your machine with the chat's alias map:

```text
The bug is in the condition that grants the doubled reward: it uses `||` instead of `&&`.

        val points = if (member.tier == "GOLD" && order.totalCents > 5_000) base * 2 else base

- `member.tier == "GOLD"` checks if the customer is top-tier.
```

The model found the bug without seeing a single real name, and the alias map never left your
computer. See the [full transcript](https://wsircam.github.io/codeveil/example/).

## Features

- **Round trip:** veil before sending, restore the answer, one alias map per chat.
- **Review before sending:** see the exact text that will leave your machine, with a leak report
  that flags real names, emails, URLs or hosts that survived.
- **Readable public APIs:** built-in lists for Android, Java, Kotlin and Apple SDKs, plus library
  packs (Retrofit, Room, RxJava, SwiftData...) that turn on when your code imports them.
- **Files, folders and pull requests:** attach files or folders, or paste a GitHub pull request
  link for a veiled review of its changes.
- **Any OpenAI-compatible provider,** including local ones such as Ollama. API keys go to the
  system keychain.
- **Local only:** a Qt Quick app for Windows, macOS and Linux. Nothing is served over the network.

## Install

Requires Python 3.12 or newer.

```
git clone https://github.com/wSircam/codeveil.git
cd codeveil
pip install ".[desktop]"
codeveil
```

Then add a provider, a model and its API key in **Settings**. Installers for Windows and macOS
will be published on the [Releases](https://github.com/wSircam/codeveil/releases) page. See
[Getting started](https://wsircam.github.io/codeveil/getting-started/) for details.

## Documentation

**https://wsircam.github.io/codeveil/**

- [How it works](https://wsircam.github.io/codeveil/how-it-works/): aliases, allowlists and the
  leak report.
- [Configuration](https://wsircam.github.io/codeveil/configuration/)
- [API keys and security](https://wsircam.github.io/codeveil/api-keys/): where keys and chats are
  stored, and the trust boundary.
- [Developers](https://wsircam.github.io/codeveil/developers/contributing/): adding languages,
  translations and builds.

## Limits

codeveil lowers what a model can learn from your code; it is not a guarantee. The structure and
logic of the code stay visible on purpose. Always check the Review tab before sending. Report
security problems as described in [SECURITY.md](SECURITY.md).

## Contributing

Contributions are welcome, especially new languages. See [CONTRIBUTING.md](CONTRIBUTING.md).
Words proposed for the allowlists get a strict review: anything added there stops being veiled
for every user.

## License

[MIT](LICENSE)
