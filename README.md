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

Two invented Kotlin files. `planRoutes` hands the ready pallets to `LoadSplitter.split`, which has
the bug: an integer division drops the last, partial truckload.

```kotlin
class DispatchPlanner(private val fleet: FleetGateway) {
    // North warehouse pallets ship first; a truck carries at most 12 pallets
    fun planRoutes(pallets: List<PalletOrder>): List<TruckLoad> {
        val queue = pallets
            .filter { it.readyAt <= Instant.now() }
            .sortedWith(compareBy({ it.warehouse != "NORTH" }, { it.readyAt }))
        return LoadSplitter.split(queue, MAX_PALLETS_PER_TRUCK)
            .map { batch -> TruckLoad(fleet.reserveTruck(), batch) }
    }
    // ...
}

object LoadSplitter {
    // Splits the queue into consecutive loads of at most `capacity` items
    fun <T> split(items: List<T>, capacity: Int): List<List<T>> {
        val loads = mutableListOf<List<T>>()
        for (i in 0 until items.size / capacity) {
            loads += items.subList(i * capacity, (i + 1) * capacity)
        }
        return loads
    }
}
```

The model receives both files with one shared alias map, and `planRoutes` in the message becomes
`fn1` too. The comments and the string are gone, while Kotlin names such as `until`, `compareBy`
and `Instant.now` stay (abridged):

```text
Every morning some pallets from the north warehouse are never assigned to a truck. A truck carries
12 pallets and north warehouse pallets must ship first. Why does `fn1` lose them? Return the fixed
function.

class Cls1(private val prop1: Cls2) {
    fun fn1(prop2: List<Cls3>): List<Cls4> {
        val prop3 = prop2
            .filter { it.prop4 <= Instant.now() }
            .sortedWith(compareBy({ it.prop5 != "STR_1" }, { it.prop4 }))
        return Cls5.split(prop3, CONST_1)
            .map { prop6 -> Cls4(prop1.fn2(), prop6) }
    }
    ...
}
object Cls5 {
    fun <T> split(items: List<T>, prop7: Int): List<List<T>> {
        val prop8 = mutableListOf<List<T>>()
        for (i in 0 until items.size / prop7) {
            prop8 += items.subList(i * prop7, (i + 1) * prop7)
        }
        ...
```

GLM-5.3-Flash followed the call into the other file and answered in aliases (excerpt):

```text
The problem is in `Cls5.split`. It only creates full truckloads: [...]
`items.size / prop7` is integer division, so the **last partial group is silently dropped**.
```

codeveil restored it locally with the alias map:

```text
The problem is in `LoadSplitter.split`. It only creates full truckloads: [...]
`items.size / capacity` is integer division, so the **last partial group is silently dropped**.
```

> **Your message is yours to write.** codeveil veils the code and the code names you mention, but
> not your sentences: "north warehouse" and "12 pallets" above reached the model as written. A
> generic message such as *"Some items that pass the filter in `planRoutes` never end up in any
> of the returned groups"* led the model to the same bug. See the
> [full example](https://wsircam.github.io/codeveil/example/) for both runs and tips.

## Features

- **Round trip:** veil before sending, restore the answer, one alias map per chat.
- **Review before sending:** see the exact text that will leave your machine, with a leak report
  that flags real names, emails, URLs or hosts that survived.
- **Readable public APIs:** built-in lists for Android, Java, Kotlin and Apple SDKs, plus library
  packs (Retrofit, Room, RxJava, SwiftData...) that turn on when your code imports them. See the
  [full list of supported libraries](https://wsircam.github.io/codeveil/libraries/) and the versions tested.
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

Then add a provider, a model and its API key in **Settings**. See
[Getting started](https://wsircam.github.io/codeveil/getting-started/) for details.

### Installers

The [Releases](https://github.com/wSircam/codeveil/releases) page has a Windows installer
(`-setup.exe`) and zip, macOS disk images (`.dmg`, Apple Silicon and Intel) and a Linux
`.tar.gz`. They are built by GitHub Actions from the tagged source and are **not code-signed**,
so the system warns the first time you open them:

- **Windows (SmartScreen):** on "Windows protected your PC", choose **More info** >
  **Run anyway**.
- **macOS (Gatekeeper):** right-click `codeveil.app` and choose **Open**, then confirm. If macOS
  offers no **Open** button, go to **System Settings** > **Privacy & Security** and choose
  **Open Anyway**, or run `xattr -dr com.apple.quarantine /Applications/codeveil.app` once.

Each release lists SHA-256 checksums in `SHA256SUMS.txt`.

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
