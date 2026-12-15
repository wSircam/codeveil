# Getting started

## Download

No Python or git needed: download a file from the
[Releases](https://github.com/wSircam/codeveil/releases) page.

=== "Windows"

    `codeveil-<version>-windows-x64-setup.exe` installs for the current user (no admin rights)
    and adds a Start menu shortcut. A plain `codeveil-<version>-windows-x64.zip` with just
    `codeveil.exe` is also available.

    The build is not signed yet, so Windows SmartScreen may warn about it ("Windows protected
    your PC"): choose **More info** > **Run anyway**.

=== "macOS"

    `codeveil-<version>-macos-arm64.dmg` (Apple Silicon) or `codeveil-<version>-macos-x86_64.dmg`
    (Intel). Open it and drag `codeveil.app` to your Applications folder.

    The build is not signed or notarized yet, so Gatekeeper blocks it the first time:
    right-click `codeveil.app` and choose **Open**, then confirm **Open**. On newer macOS
    versions, if there is no **Open** button, try to open it once, then go to
    **System Settings** > **Privacy & Security** and choose **Open Anyway**. Or run this once in
    Terminal:

    ```
    xattr -dr com.apple.quarantine /Applications/codeveil.app
    ```

=== "Linux"

    `codeveil-<version>-linux-x86_64.tar.gz`: extract it and run `codeveil/codeveil`.

Either way codeveil opens its own window; close it to stop codeveil.

## Install from source

Python 3.12 or newer. The `desktop` extra pulls in PySide6:

```
git clone https://github.com/wSircam/codeveil.git
cd codeveil
pip install ".[desktop]"
codeveil                        # opens the desktop app
```

Or run it from a checkout without installing (PySide6 must be installed in that Python, for
example `pip install "PySide6>=6.12"`):

```
python -m codeveil              # opens the desktop app (same as: python -m codeveil desktop)
python -m codeveil check-allowlist
```

Without PySide6, `python -m codeveil` prints how to install it and exits with code 2. The core and
`check-allowlist` need no dependencies.

## First run

1. Open **Settings > Providers and models** and add a provider: a name, the type (`openai` for any
   OpenAI-compatible API) and its base URL, for example `https://api.openai.com/v1` or
   `http://localhost:11434/v1` for Ollama.
2. Add at least one model and paste the provider's API key. The key goes to the system keychain
   (see [API keys and security](api-keys.md)).
3. Start a chat: type your question, paste code or attach files.
4. Open the **Review** tab before sending to see the exact veiled text that will reach the model,
   and any possible leaks.

## Run the tests

```
pip install pytest
python -m pytest -q
```

They are plain `unittest` tests, so `python -m unittest discover -s tests` also works without
installing anything. The desktop tests are skipped when PySide6 is missing.
