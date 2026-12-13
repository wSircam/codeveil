# API keys and security

## Where your API key is stored

- Keys are entered only in **Settings**. The page can write or delete a key, but it never reads or
  shows it back. Environment variables (`CODEVEIL_API_KEY_<NAME>`) are not supported.
- Saved keys go to the system keychain through
  [`keyring`](https://pypi.org/project/keyring/): Windows Credential Manager, macOS Keychain or the
  Linux Secret Service.
- Without a usable keychain (for example headless Linux) codeveil falls back to a file under
  `CODEVEIL_HOME/keys` readable only by you (mode 0600), and Settings says so.
  `"key_storage": "file"` in `config.json` forces the file.
- `CODEVEIL_HOME/keys.json` holds no secrets: it records which provider type and base URL each key
  belongs to. If that target changes (by hand or in Settings), codeveil does not send the key until
  you choose **Keep** or **Clear** in Settings.
- Moving `CODEVEIL_HOME` to another machine: paste the keys again.
- macOS: until the app is signed, each new build asks again for Keychain access; allow it.

## Your chats

`CODEVEIL_HOME` holds your chats, and chats contain your real code. When codeveil creates the
folder it restricts it to your user; an existing folder readable by others gets a warning at
startup, and a home inside the Temp folder is rejected. Keep it in your user profile, not on a
shared drive or in a repository.

## Trust boundary

codeveil protects your key against other accounts on the computer and against copies of the disk,
backups or zipped homes, as long as the keychain is used (a file fallback copied with the disk
exposes the key).

It does **not** protect against malware or other programs running as your user, or against
administrators of the computer. Hand-editing `config.json` or `keys.json` is an accepted risk: it
can break the app or send your key to another host.

## Reporting a vulnerability

Please do not open a public issue for security problems. Use
[GitHub private vulnerability reporting](https://github.com/wSircam/codeveil/security/advisories/new)
instead.
