# Building and releasing

## Desktop build

The desktop app is frozen with [PyInstaller](https://pyinstaller.org) as a one-folder build
(`packaging/codeveil.spec`) that bundles the QML files, the translations, the templates and the
data lists.

```
pip install ".[desktop]" pyinstaller
python packaging/build.py       # output in dist/release/ (--skip-installer to skip Inno Setup)
```

The raw build is `dist/codeveil/`: `codeveil` is the windowed launcher and `codeveil-cli` is the
same program with a console (`codeveil-cli --version`).

- **Windows:** the script also produces a zip and, if
  [Inno Setup](https://jrsoftware.org/isinfo.php) is installed, an installer.
- **macOS:** builds must be made on a Mac and produce a `.dmg` with `codeveil.app` for the
  machine's architecture.
- **Linux:** a `.tar.gz`.

## CI and releases

- `.github/workflows/ci.yml` runs the tests on Windows, Linux and macOS.
- `.github/workflows/release.yml` builds the release files when a `vX.Y.Z` tag is pushed (the tag
  must match `codeveil.VERSION`) or when started by hand. A tagged release also gets a
  `SHA256SUMS.txt` with the SHA-256 of every file, to check a download with
  `sha256sum -c SHA256SUMS.txt --ignore-missing` (or `Get-FileHash` on Windows).
- `.github/workflows/docs.yml` publishes this site to GitHub Pages.

The binaries are not code-signed yet: the signing steps are marked placeholders in `release.yml`,
`packaging/codeveil.spec` and `packaging/windows/codeveil.iss`.

## Release checklist

- On Windows, macOS and a desktop Linux session, the bundled `codeveil-cli --self-test` must report
  a real keychain backend (`keychain: <backend>`), not `keychain: none, file fallback`.

## Docs site

The site is built with [MkDocs Material](https://squidfunk.github.io/mkdocs-material/) from the
`docs/` folder and `mkdocs.yml`. To preview it locally:

```
pip install -r docs/requirements.txt
mkdocs serve
```
